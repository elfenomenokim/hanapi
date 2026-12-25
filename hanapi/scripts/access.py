"""Credential discovery, safe error advice and one read-only probe per issuer."""
import json
from functools import lru_cache
from pathlib import Path
import re
import urllib.parse

import _common as cli
from _common import APIError

ROOT = Path(__file__).resolve().parent.parent
FINRA = ('FINRA_API_CLIENT_ID', 'FINRA_API_CLIENT_SECRET')
PORTAL = 'DATA_GO_KR_SERVICE_KEY'


def generate_registry(catalog):
    keys = {}
    for row in catalog['commands']:
        for name in row['keys']:
            info = keys.setdefault(name, {'key': name, **catalog['key_metadata'][name], 'unlocks': 0})
            info['unlocks'] += 1
    return dict(sorted(keys.items()))


@lru_cache(maxsize=1)
def registry():
    return json.loads((ROOT / 'keys.json').read_text(encoding='utf-8'))


ACTIONS = {
    'missing_key': 'Get a key at the URL, then run ' + cli.SETUP_COMMAND + ' --key {key}' +
                   ('=VALUE.' if cli.EXTRA_KEY_FILES else ' and enter it at the hidden prompt.'),
    'not_registered': 'Check the key and apply for this dataset (활용신청) at the URL. If already approved, check activation before retrying.',
    'key_pending': 'Approval has not taken effect. Wait for activation and retry doctor --json.',
    'key_expired': 'Renew the key or dataset authorization at the URL, then repeat setup.',
    'quota_exceeded': 'Wait for the quota to reset or request a larger allowance at the URL.',
    'upstream_error': 'Check provider status and access restrictions before retrying.',
}


def error_code(exc, key):
    code = exc.code
    provider = str(exc.details.get('resultCode', exc.details.get('provider_code', '')))
    message = (str(exc.message) + ' ' + str(exc.details.get('provider_message', ''))).upper()
    if code == 'key_missing':
        return 'missing_key'
    if code in ('quota', 'quota_exceeded') or exc.details.get('http_status') == 429:
        return 'quota_exceeded'
    if code not in ('http_error', 'api_error', 'auth_error', 'invalid_response', 'upstream_error', 'not_applied', 'not_registered'):
        return code
    if re.search(r'NOT[_ ](?:YET[_ ])?ACTIV(?:E|ATED)|KEY_PENDING|활성화 대기|승인 후 반영|승인 대기', message):
        return 'key_pending'
    if code in ('not_applied', 'not_registered'):
        return 'not_registered'
    if re.search(r'EXPIRED|만료|DEADLINE_HAS_EXPIRED', message):
        return 'key_expired'
    if re.search(r'LIMITED_NUMBER_OF_SERVICE_REQUESTS|QUOTA_EXCEEDED|한도.{0,10}초과|호출.{0,10}초과', message):
        return 'quota_exceeded'
    if key == 'KIPRIS_API_KEY' and provider == '22':
        return 'quota_exceeded'
    if key == PORTAL:
        if provider in ('20', '30') or 'SERVICE_KEY_IS_NOT_REGISTERED' in message:
            return 'not_registered'
        if provider == '31':
            return 'key_expired'
        if provider == '22':
            return 'quota_exceeded'
    if key == 'KOSIS_API_KEY' and provider == '12':
        return 'key_expired'
    if key == 'OPEN_DART_API_KEY' and provider == '020':
        return 'quota_exceeded'
    if key == 'OPEN_DART_API_KEY' and provider == '010':
        return 'not_registered'
    if key == 'ECOS_API_KEY' and provider == 'ERROR-336':
        return 'quota_exceeded'
    return 'upstream_error'


def describe_error(exc, context):
    name = context.get('key')
    code = error_code(exc, name)
    action = exc.action or context.get('action')
    error = {'code': code, 'message': exc.message, 'action': action}
    if code not in ACTIONS:
        return error
    info = registry().get(name, {})
    url = exc.details.get('application') or (context.get('application') if name == PORTAL else None)
    url = url or info.get('signup_url') or action
    advice = ACTIONS[code].format(key=name or 'NAME')
    if code == 'upstream_error' and exc.code == 'auth_error':
        advice = 'Check credentials, service approval and any registered IP restrictions at the URL.'
    if name == 'FOODSAFETY_API_KEY' and context.get('service') == 'C002':
        info = {**info, 'keyless_alternative': None}
    if name == 'KRX_OPEN_API_AUTH_KEY':
        advice = 'For stocks use krx daily with DATA_GO_KR_SERVICE_KEY; for other series see specs/krx.json.'
    error.update(key=name, url=url, action=advice, keyless_alternative=info.get('keyless_alternative'))
    if exc.code != code:
        error['legacy_code'] = exc.code
    return error


def probe(name):
    """Use the regular decoders. Never use cached data, sample credentials or a multi-call lookup."""
    if name == PORTAL:
        import krdata
        data = krdata.data_call('FSC_STOCK_PRICE', 'getStockPriceInfo_V2',
                                {'basDt': '20261027', 'resultType': 'json'}, 1, 1)
        if not data['resultCode']:
            raise APIError('invalid_response', 'Missing FSC result code.')
    elif name == 'KRX_OPEN_API_AUTH_KEY':
        import krdata
        krdata.registry_call('krx', 'bon_dd_trd', ['basDd=20261027'])
    elif name == 'OPEN_DART_API_KEY':
        import krdata
        krdata.registry_call('dart', 'company', ['corp_code=00126380'])
    elif name == 'ECOS_API_KEY':
        key = urllib.parse.quote(cli.credential(name), safe='')
        data = cli.fetch_json(f'https://ecos.bok.or.kr/api/KeyStatisticList/{key}/json/kr/1/1/')
        if 'KeyStatisticList' not in data:
            result = data.get('RESULT') or {}
            raise APIError('http_error', result.get('MESSAGE') or 'Invalid ECOS response.', resultCode=result.get('CODE'))
    elif name == 'KOSIS_API_KEY':
        import kosis
        rows = kosis.request('statisticsList.do', cli.credential(name), method='getList', vwCd='MT_ZTITLE', parentListId='A')
        if not isinstance(rows, list):
            raise APIError('invalid_response', 'Invalid KOSIS response.')
    elif name == 'LAW_GO_KR_OC':
        import law
        law.request('lawSearch.do', 'law', query='근로기준법', display=1)
    elif name == 'KIPRIS_API_KEY':
        import kipris
        kipris.request(kipris.KIPO, 'getWordSearch', {'word': '센서', 'year': 0, 'numOfRows': 1, 'pageNo': 1})
    elif name == 'KOBIS_API_KEY':
        import kobis
        kobis.call('searchDailyBoxOfficeList', {'targetDt': '20261027', 'itemPerPage': '1'})
    elif name == 'FOODSAFETY_API_KEY':
        import foodsafety
        foodsafety.live_call('COOKRCP01', rows=1)
    elif name == 'MAFRA_API_KEY':
        import public_lookups
        public_lookups.mafra_call('basic', {}, 1)
    elif name == 'GG_OPENAPI_KEY':
        import gg
        gg.page('ParkingPlace', rows=1)
    elif name == 'SEOUL_OPENAPI_KEY':
        import seoul
        seoul.call('culturalEventInfo', rows=1)
    elif name == 'SEOUL_SUBWAY_REALTIME_KEY':
        import seoul_subway
        seoul_subway.call('realtimeStationArrival', {'station': '강남'}, rows=1)
    elif name in FINRA:
        import finra
        finra.token(verify=True)
    elif name == 'ITS_API_KEY':
        import its
        its.fetch_box(its.REGIONS['서울'], verify=True)
    else:
        raise APIError('invalid_params', 'Unknown key.')


STATUSES = {'missing_key': 'missing', 'not_registered': 'not_registered', 'key_pending': 'pending',
            'key_expired': 'expired', 'quota_exceeded': 'quota'}


def check(name, candidates=None):
    previous = cli._context.copy()
    cli._context.clear()
    cli.context(probe=True, key=name)
    cli._probe_keys.update(candidates or {})
    try:
        cli.credential(name)
        if name in FINRA:
            for part in FINRA:
                cli.credential(part)
        probe(name)
        return {'status': 'ok'}
    except APIError as exc:
        error = exc.error()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        error = APIError('upstream_error', 'Could not validate the provider response.').error()
    finally:
        cli._context.clear()
        cli._context.update(previous)
        cli._probe_keys.clear()
    # Never include provider text, a credential-bearing URL or a response body in setup or doctor.
    error.pop('message', None)
    return {'status': STATUSES.get(error['code'], 'upstream_error'), 'error': error}


def doctor(names=None):
    results = {}
    pair = None
    for name in names or registry():
        if name not in registry():
            raise APIError('invalid_params', 'Unknown key name.')
        if name in FINRA and all(cli.env(k) for k in FINRA):
            if pair is None:
                pair = check(name)
            result = pair
        else:
            result = check(name)
        results[name] = {'probe': registry()[name]['probe'], **result}
    return {'keys': results}


def setup(assignments):
    candidates = {}
    for assignment in assignments:
        name, sep, value = assignment.partition('=')
        if (not sep or name not in registry() or name in candidates or not value or value in ('test', 'sample') or
                not value.isprintable() or value != value.strip() or value[0] in "'\"" or value[-1] in "'\""):
            raise APIError('invalid_params', 'Use --key NAME=VALUE with a known name and one nonempty line.')
        candidates[name] = value
    if len(candidates) != 1 and set(candidates) != set(FINRA):
        raise APIError('invalid_params', 'Set one key at a time, or both FINRA credentials together.')
    result = check(next(iter(candidates)), candidates)
    existing = cli.read_pairs(cli.KEY_FILE)
    # data.go.kr answers a wrong key and a good key without approval for the probed dataset alike,
    # so a first key is kept and reported as unverified. It never replaces a stored one.
    unverified = result['status'] == 'not_registered' and PORTAL in candidates and PORTAL not in existing
    if result['status'] != 'ok' and not unverified:
        return {'ok': False, **result}
    existing.update(candidates)
    cli.private_write(cli.KEY_FILE, ''.join(f'{k}={v}\n' for k, v in sorted(existing.items())))
    note = {'note': '저장했지만 확인은 못 했습니다. 주식시세를 신청하지 않은 키는 여기서 확인되지 않습니다. '
                    '활용신청한 자료를 조회해 보세요. Saved, not verified: query a dataset you applied for.'}
    return {'ok': True, 'stored': list(candidates), 'status': 'unverified' if unverified else 'ok',
            **(note if unverified else {}),
            'path': f'~/.config/{cli.CONFIG_NAME}/keys.env',
            'shadowed': [name for name, value in candidates.items() if cli.env(name) != value]}


if __name__ == '__main__':
    data = generate_registry(json.loads((ROOT / 'commands.json').read_text(encoding='utf-8')))
    (ROOT / 'keys.json').write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
