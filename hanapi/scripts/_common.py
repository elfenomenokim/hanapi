"""Shared credentials, read-only HTTP, cache and CLI envelopes."""
import argparse
import functools
import http.client
import json
import os
from pathlib import Path
import re
import shlex
import socket
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

# A source checkout can add credential locations without shipping them to users.
CONFIG_NAME, EXTRA_KEY_FILES, SETUP_COMMAND = 'hanapi', (), 'hanapi setup'
if Path(__file__).with_name('_site_keys.py').is_file():
    from _site_keys import CONFIG_NAME, EXTRA_KEY_FILES, SETUP_COMMAND

KEY_FILE = Path.home() / '.config' / CONFIG_NAME / 'keys.env'


def law_argv(args):
    root = Path(__file__).resolve().parent.parent
    spec = str(root / 'specs/law.json')
    if CONFIG_NAME == 'hanapi':
        leaf = 'hanapi-law.exe' if os.name == 'nt' else 'hanapi-law'
        return [str(root / 'bin' / leaf), spec, *args]
    binary = os.environ.get('FENO_SEARCH_RS_BIN') or str(Path.home() / '.local/bin/feno-search-rs')
    return [binary, '--law', spec, *args]


def law_result(args, *, probe=False):
    import subprocess
    env = os.environ.copy()
    if probe:
        # Setup's candidate is scoped to this read-only subprocess, never in argv.
        env['LAW_GO_KR_OC'] = credential('LAW_GO_KR_OC')
    try:
        result = subprocess.run(law_argv(args), env=env, capture_output=True, encoding='utf-8', timeout=90)
        body = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise APIError('upstream_error', 'Could not validate the provider response.') from None
    context(source=body['source'])
    if not body['ok']:
        error = body['error']
        details = {k: v for k,v in body.items() if k not in ('ok','module','command','credential','source','license','error')}
        raise APIError(error.get('legacy_code', error['code']), error['message'], **details)
    return body


def read_pairs(path):
    """Plain dotenv records only. Never execute user configuration."""
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except FileNotFoundError:
        return {}
    pairs = {}
    for line in lines:
        key, sep, value = line.strip().removeprefix('export ').partition('=')
        if sep and key.isidentifier():
            pairs[key] = value.strip().strip("'\"")
    return pairs


def load_api_key(name, *, env_aliases=(), fallback_paths=()):
    names = (name, *env_aliases)
    for key in names:
        if os.environ.get(key):
            return os.environ[key]
    for path in (*EXTRA_KEY_FILES, *fallback_paths):
        pairs = read_pairs(Path(path))
        for key in names:
            if pairs.get(key):
                return pairs[key]
    return None


def private_write(path, text):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as f:
        try:
            os.fchmod(f.fileno(), 0o600)
            f.write(text)
            f.close()
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)

CACHE_DIR = Path.home() / '.cache' / CONFIG_NAME
USER_AGENT = CONFIG_NAME + '/1.0'
TIMEOUT = 30
ALIASES = {'FINRA_API_CLIENT_ID': ('FINRA_API_CLIENT',),
           'FINRA_API_CLIENT_SECRET': ('FINRA_API_SECRET',)}
SECTIONS = {'gg': 'https://data.gg.go.kr/', 'kipris': 'https://plus.kipris.or.kr/portal/main/contents.do?menuNo=210165', 'law': 'https://open.law.go.kr/', 'krdata': 'https://www.data.go.kr/',
            'foodsafety': 'https://www.foodsafetykorea.go.kr/api/openApiInfo.do',
            'kobis': 'https://www.kobis.or.kr/kobisopenapi/homepg/apiservice/searchServiceInfo.do',
            'ecos': 'https://ecos.bok.or.kr/api/', 'kosis': 'https://kosis.kr/openapi/',
            'nps': 'data/nps_values.json', 'kev': 'https://www.cisa.gov/known-exploited-vulnerabilities-catalog', 'finra': 'https://developer.finra.org/docs#authorization',
            'its': 'https://www.its.go.kr/'}
SOURCES = {'gg': 'https://data.gg.go.kr/', 'kipris': 'http://plus.kipris.or.kr/', 'law': 'https://www.law.go.kr/DRF/', 'krdata': 'https://www.data.go.kr/',
           'foodsafety': 'http://openapi.foodsafetykorea.go.kr/api/',
           'kobis': 'https://www.kobis.or.kr/kobisopenapi/webservice/rest/',
           'ecos': 'https://ecos.bok.or.kr/api/', 'kosis': 'https://kosis.kr/openapi/',
           'nps': 'https://www.nps.or.kr/', 'kev': 'https://www.cisa.gov/known-exploited-vulnerabilities-catalog', 'finra': 'https://api.finra.org/',
           'its': 'https://openapi.its.go.kr:9443/'}
_context = {}
_probe_keys = {}
_secret_values = set()


class APIError(Exception):
    def __init__(self, code, message, action=None, **details):
        self.code, self.message, self.action, self.details = code, message, action, details

    def error(self):
        from access import describe_error
        return describe_error(self, _context)


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.add_argument('--all', action='store_true', default=argparse.SUPPRESS,
                          help='show all retrieved rows and full text; retrieval/page limits still apply')

        self.add_argument('--fields', default=argparse.SUPPRESS, help='comma-separated fields, e.g. items.itmsNm,items.clpr')
        self.add_argument('--limit', type=int, default=argparse.SUPPRESS, help='positive maximum rows per list')
        self.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='JSON output (default)')

    def parse_args(self, *args, **kwargs):
        result = super().parse_args(*args, **kwargs)
        if getattr(result, 'limit', 1) < 1:
            self.error('--limit must be positive')
        context(fields=getattr(result, 'fields', None), limit=getattr(result, 'limit', None))
        return result

    def error(self, message):
        # argparse's own words are the diagnosis ("unrecognized arguments: 제2조"); dropping them
        # for a generic phrase turned a quoting mistake into an HTTP/credential reply (audit #60).
        hint = None
        if 'unrecognized arguments' in message:
            hint = ('값에 공백이 있으면 따옴표로 묶으세요: --name "근로기준법 시행령" · '
                    '인수 형식은 --help')
        raise APIError('usage_error', '명령 인수를 확인하세요: ' + message.strip(),
                       action=self.prog+' --help', parse_error=message.strip(), usage_hint=hint)


def env(name, default=None):
    value = _probe_keys.get(name) or load_api_key(name, env_aliases=ALIASES.get(name, ()),
                                                 fallback_paths=(str(KEY_FILE),))
    if value and value not in ('test', 'sample') and re.search(r'KEY|SECRET|CLIENT|TOKEN|_OC$', name):
        _secret_values.add(value)
    return value if value is not None else default


def credential(name, sample=None, label='sample'):
    context(key=name)
    value = env(name)
    if value:
        context(credential=label if sample is not None and value == sample else 'configured')
        return value
    if sample is not None:
        context(credential=label)
        return sample
    raise APIError('key_missing', 'API 인증키가 없습니다.', action=_context.get('action'))


def context(**values):
    _context.update(values)


def safe_url(url, public_sample=False):
    parts = urllib.parse.urlsplit(url)
    sensitive = re.compile(r'key|token|secret|password|^oc$|^authorization$', re.I)
    pairs = [(key, '[redacted]' if sensitive.search(key) and not (public_sample and key == 'OC' and value == 'test') else value)
             for key, value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)]
    path = re.sub(r'(/api/[^/]+/)[^/]+(/(?:json|xml)/)', r'\1[redacted]\2', parts.path)
    result = urllib.parse.urlunsplit((parts.scheme, parts.netloc.rsplit('@', 1)[-1], path,
                                    urllib.parse.urlencode(pairs), parts.fragment))
    for value in _secret_values:
        if len(value) > 3:
            result = result.replace(value, '[redacted]').replace(urllib.parse.quote(value, safe=''), '[redacted]')
    return result


def fetch(url, params=None, headers=None, body=None, method=None, classify_http_error=None):
    if params:
        url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params)
    context(source=safe_url(url))
    req = urllib.request.Request(url, data=body, method=method,
                                 headers={'User-Agent': USER_AGENT, **(headers or {})})
    attempts = 1 if _context.get('probe') else 2
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=8 if _context.get('probe') else TIMEOUT) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read(4096).decode('utf-8', errors='replace')
            if classify_http_error is not None:
                classified = classify_http_error(exc.code, detail)
                if classified is not None:
                    raise classified from None
            if 'SERVICE_KEY_IS_NOT_REGISTERED' in detail:
                raise APIError('not_applied', '서비스키와 해당 데이터셋의 활용신청 상태를 확인하세요.',
                               http_status=exc.code, resultCode='30') from None
            if 'SERVICE_KEY_IS_NOT_ACTIVATED' in detail:
                raise APIError('key_pending', '승인된 인증키가 아직 활성화되지 않았습니다.', http_status=exc.code) from None
            try:
                gateway = ET.fromstring(detail)
                provider_code = gateway.findtext('.//returnReasonCode')
                provider_message = gateway.findtext('.//returnAuthMsg') or gateway.findtext('.//errMsg')
            except ET.ParseError:
                provider_code = provider_message = None
            if provider_code:
                code = 'not_found' if provider_code == '12' else 'auth_error' if provider_code in ('20','21','30','31','32') else 'http_error'
                raise APIError(code, f'제공기관 resultCode={provider_code}, resultMsg={provider_message}',
                               http_status=exc.code, resultCode=provider_code, provider_message=provider_message) from None
            code = 'auth_error' if exc.code in (401, 403) else 'not_found' if exc.code == 404 else 'http_error'
            raise APIError(code, f'공식 API가 HTTP {exc.code}로 응답했습니다.', http_status=exc.code) from None
        except (urllib.error.URLError, TimeoutError, socket.timeout, http.client.HTTPException, ConnectionError):
            if attempt + 1 == attempts:
                raise APIError('http_error', '연결 오류로 조회하지 못했습니다.') from None
            # Exactly one retry for transport failures; HTTP answers never retry.


def fetch_json(url, **kwargs):
    try:
        return json.loads(fetch(url, **kwargs))
    except (ValueError, UnicodeDecodeError):
        raise APIError('http_error', 'API 응답 형식을 확인할 수 없습니다.') from None


def cache_path(name):
    path = CACHE_DIR / name
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def read_cache(name, ttl):
    path = cache_path(name)
    try:
        if time.time() - path.stat().st_mtime < ttl:
            return json.loads(path.read_text())
    except (OSError, ValueError):
        pass
    return None


def write_cache(name, value):
    path = cache_path(name)
    # The temporary file gets its final 0600 mode at creation, not by a chmod after.
    private_write(path, json.dumps(value, ensure_ascii=False))


def sanitized(value):
    if isinstance(value, dict):
        return {key: sanitized(item) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitized(item) for item in value]
    if isinstance(value, str):
        if value.startswith(('https://', 'http://')):
            value = safe_url(value, public_sample=True)
        for secret in _secret_values:
            if len(secret) > 3:
                value = value.replace(secret, '[redacted]')
        return value
    return value


def output_all():
    return '--all' in sys.argv


def project(value, fields):
    """Select dotted paths through lists; retain errors and provenance even on a narrow selection."""
    if not fields or not isinstance(value, dict) or value.get('ok') is False:
        return value
    tree = {}
    for field in fields.split(','):
        parts = field.strip().split('.')
        if not all(parts):
            raise APIError('usage_error', '--fields requires comma-separated field names')
        if len(parts) == 1 and parts[0] not in value:
            for name in ('items', 'OutBlock_1'):
                if name in value:
                    parts.insert(0, name)
                    break
        node = tree
        for part in parts:
            node = node.setdefault(part, {})

    def select(item, wanted):
        if not wanted:
            return item
        if isinstance(item, list):
            return [select(row, wanted) for row in item]
        if isinstance(item, dict):
            return {key: select(v, wanted.get(key)) for key, v in item.items()
                    if key in wanted or key in ('ok', 'error', 'source', 'license', 'attribution')}
        return item
    return select(value, tree)


def bound_output(value, path='', changes=None, limit=20):
    """Trim presentation only, after retrieval/filtering/counting has finished."""
    if changes is None: changes = []
    if isinstance(value, dict):
        # dict keys are not always strings (e.g. rates_by_year uses an int year)
        return {key: bound_output(item, path+'.'+str(key) if path else str(key), changes, limit) for key, item in value.items()}
    if isinstance(value, list):
        shown = []
        size = 0
        for index, item in enumerate(value[:limit]):
            note_start = len(changes)
            candidate = bound_output(item, f'{path}[{index}]', changes, limit)
            length = len(json.dumps(candidate, ensure_ascii=False))
            if not output_all() and shown and size+length > 24000:
                del changes[note_start:]
                break
            shown.append(candidate); size += length
        if len(shown) < len(value):
            changes.append({'path':path, 'total':len(value), 'shown':len(shown), 'truncated':len(value)-len(shown)})
        return shown
    if not output_all() and isinstance(value, str) and len(value) > 6000:
        changes.append({'path':path, 'characters':len(value), 'shown_characters':6000, 'truncated_characters':len(value)-6000})
        return value[:6000]+'… [--all for full text]'
    return value


def quiet_pipe(main):
    """Let a command end without a traceback when its reader stops early, as in `| head`."""
    @functools.wraps(main)
    def wrapped(*args, **kwargs):
        try:
            try:
                return main(*args, **kwargs)
            finally:
                if not sys.stdout.closed:  # the MCP server closes it
                    sys.stdout.flush()  # also after argparse printed --help and raised SystemExit
        except BrokenPipeError:
            # Python flushes stdout once more at exit; the rest goes to devnull.
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
            return 141  # 128 + SIGPIPE, what a shell reports for cat or grep
    return wrapped


@quiet_pipe
def run(module, main, markdown=None):
    _context.clear()
    context(module=module, command=next((v for v in sys.argv[1:] if not v.startswith('-')), ''),
            credential='none', source=SOURCES[module], license=None, action=SECTIONS[module])
    try:
        result = main()
        payload = {'ok': True, **{k: _context[k] for k in ('module', 'command', 'credential', 'source', 'license')},
                   **(result if isinstance(result, dict) else {'items': result}), 'error': None}
        payload = project(payload, _context.get('fields'))
    except APIError as exc:
        payload = {'ok': False, **{k: _context[k] for k in ('module', 'command', 'credential', 'source', 'license')},
                   **exc.details, 'error': exc.error()}
    except Exception as exc:
        if isinstance(exc, ValueError):
            error = {'code':'invalid_params', 'message':'인수 값을 확인하세요.', 'action':_context['action']}
        elif isinstance(exc, OSError):
            error = {'code':'io_error', 'message':'파일을 읽거나 쓸 수 없습니다.', 'action':_context['action']}
        else:
            frames = traceback.extract_tb(exc.__traceback__)
            frame = next((f for f in reversed(frames) if Path(f.filename).resolve().parent == Path(__file__).resolve().parent and Path(f.filename).name != '_common.py'), frames[-1])
            error = {'code':'internal_error', 'message':'도구 내부 오류입니다.',
                     'exception_type':type(exc).__name__,
                     'location':{'file':Path(frame.filename).name,'line':frame.lineno,'function':frame.name},
                     'action':_context['action']}
        payload = {'ok':False, **{k:_context[k] for k in ('module','command','credential','source','license')}, 'error':error}
    payload = sanitized(payload)
    if (module != 'gg' and not output_all()) or _context.get('limit'):
        changes = []
        limit = _context.get('limit') or 20
        payload = bound_output(payload, changes=changes, limit=limit)
        if changes:
            payload['output_limits'] = {'max_rows_per_list':limit, 'all_flag':'--all',
                                        'truncated':sum(c.get('truncated', 0) for c in changes),
                                        'truncated_characters':sum(c.get('truncated_characters', 0) for c in changes), 'details':changes}
    if markdown and '--md' in sys.argv and '--json' not in sys.argv and not _context.get('fields'):
        print(markdown(payload))
        if payload.get('output_limits'):
            limits = payload['output_limits']
            print(f"\nOutput truncated: {limits['truncated']} rows, {limits['truncated_characters']} characters; use --all for full retrieved output.")
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload['ok'] else 1


def operation_params(operation, supplied=None, automatic=None):
    """Keep sample transport defaults, then validate caller-selected fields."""
    from datetime import datetime, timedelta, timezone
    sample = operation.get('sample') or {}
    transport = {'servicekey', 'type', '_type', 'format', 'dataformat', 'datatype', 'returntype', 'resulttype',
                 'pageno', 'numofrows', 'perpage', 'page'}
    params = dict(sample) if supplied is None else {
        **{key: value for key, value in sample.items() if key.lower() in transport},
        **supplied}
    for key in ('body', 'businesses'):
        if isinstance(params.get(key), str):
            try:
                params[key] = json.loads(params[key])
            except ValueError:
                raise APIError('invalid_params', f'{key}는 JSON 형식이어야 합니다.') from None
    if supplied is None:
        today = datetime.now(timezone(timedelta(hours=9))).date()
        previous = today - timedelta(days=1)
        while previous.weekday() >= 5:
            previous -= timedelta(days=1)
        verified = operation.get('verified') or {}
        try:
            anchor = datetime.fromisoformat(verified.get('at', '')[:10]).date()
        except (ValueError, TypeError, AttributeError):
            anchor = today
        shift = today - anchor
        for field in operation.get('params', []):
            name = field['name']
            value = str(params.get(name, ''))
            hint = (str(field.get('format', '')) + ' ' + field.get('desc_ko', '')).lower()
            # Event identifiers/effective record dates stay tied to their record.
            if any(x in name.lower() for x in ('rgtstd', 'issu_ymd', 'applicationnumber',
                                              'applicationdate', 'registrationdate', 'registerdate',
                                              'publicationdate', 'opendate', 'start_dt')) or name in ('efYd', 'ancYd'):
                continue
            date_field = any(x in hint for x in ('yyyy', '년월', '일자', '기준일', '조회연월', '사업연도', '연도', '년도')) or bool(re.search(r'year|yymm|date|Dt$|Dd$|Yy$|_de$', name))
            if not date_field:
                continue
            if re.fullmatch(r'\d{6}', value):
                index = int(value[:4])*12 + int(value[4:])-1 + (today.year-anchor.year)*12 + today.month-anchor.month
                year, month = divmod(index, 12)
                params[name] = f'{year:04d}{month+1:02d}'
            elif re.fullmatch(r'\d{8}(?:\d{4}(?:\d{2})?)?', value) or re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
                fmt = '%Y-%m-%d' if '-' in value else {8: '%Y%m%d', 12: '%Y%m%d%H%M', 14: '%Y%m%d%H%M%S'}[len(value)]
                try:
                    chosen = datetime.strptime(value, fmt) + shift
                except ValueError:
                    continue
                if name == 'basDd':
                    while chosen.weekday() >= 5:
                        chosen -= timedelta(days=1)
                params[name] = chosen.strftime(fmt)
            elif re.fullmatch(r'\d{4}', value):
                params[name] = str(today.year-(1 if today.month >= 4 else 2)) if name == 'bsns_year' else str(int(value)+today.year-anchor.year)
    available = {**(automatic or {}), **params}
    if isinstance(params.get('body'), dict):
        available.update(params['body'])

    def present(name):
        values = [available]
        for part in name.replace('[]', '.[]').split('.'):
            if part == '[]':
                values = [item for value in values if isinstance(value, list) for item in value]
            else:
                values = [value.get(part) if isinstance(value, dict) else None for value in values]
            if not values or any(value in (None, '', [], {}) for value in values):
                return False
        return True
    missing = [p['name'] for p in operation.get('params', [])
               if p.get('required') and not present(p['name'])]
    if missing:
        raise APIError('missing_params', '필수 파라미터 누락: ' + ', '.join(missing),
                       missing_params=missing)
    return params


def param_pairs(values):
    result = {}
    for item in values:
        name, sep, value = item.partition('=')
        if not sep or not name or re.fullmatch(r'(?:servicekey|accesskey|apikey|crtfc_key|auth_key|oc|authorization|token|.*secret.*)', name, re.I):
            raise APIError('invalid_params', '파라미터는 인증정보를 제외한 이름=값으로 지정하세요.')
        result[name] = value
    return result


def operation_registry(source):
    path = Path(__file__).resolve().parent.parent / 'specs' / (source + '.json')
    if not path.is_file():
        raise APIError('registry_missing', f'작업 명세가 아직 통합되지 않았습니다: {source}')
    return json.loads(path.read_text())
