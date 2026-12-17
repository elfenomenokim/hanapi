#!/usr/bin/env python3
"""FoodSafety Korea snapshots and bounded live API calls."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import csv
import datetime as dt
import gzip
from pathlib import Path
import urllib.parse
import _common
from _common import APIError, Parser, credential, context, fetch_json, operation_registry, param_pairs, run

SNAPSHOT_DATE = '2026-10-28'
SNAPSHOT_DIR = Path(__file__).resolve().parent.parent / 'data/foodsafety'
STATIC_SERVICES = {'COOKRCP01', 'I0760', 'I-0040', 'I-0050'}
RECALL_SERVICES = {'I0490', 'I2810'}
LIVE_ONLY_SERVICES = {'C002'}
KST = dt.timezone(dt.timedelta(hours=9))
ATTRIBUTION = '식품의약품안전처 식품안전나라'


def known_services():
    """The service ids this tool exposes, with what each one answers."""
    return [{'id': o['id'], 'title_ko': o.get('title_ko'), 'retrieval': (
        'snapshot' if o['id'] in STATIC_SERVICES else 'live' if o['id'] in LIVE_ONLY_SERVICES else 'live+snapshot-fallback')}
        for o in operation_registry('foodsafety')['endpoints']]


def operation(service, filters, rows, start):
    spec = operation_registry('foodsafety')
    op = next((o for o in spec['endpoints'] if o['id'] == service), None)
    if op is None:
        services = known_services()
        raise APIError('not_found', '등록되지 않은 식품안전나라 서비스: ' + service
                       + ' (이 도구가 제공하는 서비스: ' + ', '.join(s['id'] for s in services) + ')',
                       services=services,
                       hint='가공식품 원재료는 C002 또는 `ingredients {제품명}`입니다. 목록에 없는 서비스는 이 도구가 다루지 않습니다.')
    if not 1 <= rows <= 1000 or start < 1:
        raise APIError('usage_error', '--rows는 1~1000, --start는 1 이상이어야 합니다.',
                       action='foodsafety.py --help', rows=rows, start=start)
    path_fields = {'keyId', 'serviceId', 'dataType', 'startIdx', 'endIdx'}
    allowed = {p['name'] for p in op['params']} - path_fields
    if set(filters) - allowed: raise APIError('invalid_params', '지원하지 않는 검색 필드입니다.', fields=sorted(allowed))
    context(source=op['spec_url'], action=op['spec_url'], license=None)
    return spec, op


def snapshot(service, filters=None, rows=10, start=1, keyword=None):
    filters = filters or {}
    _, op = operation(service, filters, rows, start)
    path = SNAPSHOT_DIR / (service + '_20261028.csv.gz')
    try:
        with gzip.open(path, 'rt', encoding='utf-8-sig', newline='') as handle:
            reader = csv.DictReader(handle)
            missing = set(filters) - set(reader.fieldnames or [])
            if missing:
                raise APIError('invalid_params', '전체 다운로드에 없는 검색 필드입니다. --live로 조회하세요.', fields=sorted(missing))
            source_rows = list(reader)
    except FileNotFoundError:
        raise APIError('not_found', '식품안전나라 스냅샷 파일이 없습니다.', snapshot_file=path.name) from None
    matches = [row for row in source_rows
               if all(str(value) in row.get(field, '') for field, value in filters.items())
               and (keyword is None or any(keyword in row.get(field, '') for field in ('RCP_NM', 'RCP_PARTS_DTLS')))]
    items = matches[start-1:] if _common.output_all() else matches[start-1:start+rows-1]
    context(credential='none', source=op['spec_url'])
    return {'service': service, 'retrieval': 'snapshot', 'snapshot_date': SNAPSHOT_DATE,
            'snapshot_file': 'data/foodsafety/' + path.name, 'source': op['spec_url'],
            'source_name': '식품안전나라 전체 다운로드', 'items': items,
            'totalCount': len(matches), 'returned': len(items), 'truncated':max(0,len(matches)-start+1-len(items)), 'all_flag':'--all', 'scanned': len(source_rows),
            'search_complete': True, 'range': {'start': start, 'end': start+len(items)-1 if _common.output_all() else start+rows-1},
            'license': None, 'attribution': ATTRIBUTION, 'note': '기준일 2026-10-28 식품안전나라 전체 다운로드 자료입니다.'}


def live_call(service, filters=None, rows=10, start=1):
    filters = filters or {}
    spec, op = operation(service, filters, rows, start)
    context(service=service)
    key = credential('FOODSAFETY_API_KEY')
    url = spec['base_url'] + key + '/' + service + '/json/' + str(start) + '/' + str(start + rows - 1)
    if filters:
        url += '/' + urllib.parse.urlencode(filters, quote_via=urllib.parse.quote)
    payload = fetch_json(url)
    body = payload.get(service) or {}
    result = body.get('RESULT') or payload.get('RESULT') or {}
    code = str(result.get('CODE', ''))
    if code == 'INFO-110':
        # A valid key can still lack approval for an individual dataset.
        raise APIError('not_applied', '식품안전나라 ' + service + ' 활용신청이 필요합니다: '
                       + str(result.get('MSG') or ''), action=op.get('spec_url'), resultCode=code,
                       application=op.get('spec_url'))
    if code not in ('INFO-000', 'INFO-200'):
        kind = 'quota_exceeded' if code in ('INFO-300', 'INFO-310', 'INFO-320', 'INFO-330', 'ERROR-503') else 'auth_error' if code in ('INFO-100', 'INFO-120', 'INFO-400', 'INFO-600') else 'http_error'
        raise APIError(kind, '식품안전나라 ' + code + ': ' + str(result.get('MSG') or ''), resultCode=code)
    values = body.get('row') or []
    items = values if isinstance(values, list) else [values]
    total = int(body.get('total_count') or 0)
    total_basis = 'matches'
    if filters and op.get('total_count_with_filter') == 'window':
        # Measured on C002 (2026-11-29): with a filter the gateway returns the requested
        # window size, not the number of matching rows, so it is not a match total.
        total_basis = 'window'
    return {'service': service, 'retrieval': 'live', 'items': items, 'totalCount': total,
            'total_count_basis': total_basis, 'returned': len(items),
            'range': {'start': start, 'end': start + rows - 1}, 'resultCode': code,
            'provider_message': result.get('MSG'), 'source': _common._context.get('source'),
            'license': None, 'attribution': ATTRIBUTION, 'quota': spec['quota']}


def call(service, filters=None, rows=10, start=1, live=False):
    if live: return live_call(service, filters, rows, start)
    if service in STATIC_SERVICES: return snapshot(service, filters, rows, start)
    if service in LIVE_ONLY_SERVICES:
        # C002 has no bundled download; the API is the only source, and it keeps the
        # 06:00-19:00 KST window, so an out-of-window call is named instead of retried.
        if not 6 <= dt.datetime.now(KST).hour < 19:
            raise APIError('outside_api_window', '식품안전나라 API 제공시간은 06:00–19:00 KST입니다.',
                           service=service, window_kst='06:00-19:00')
        return live_call(service, filters, rows, start)
    if service in RECALL_SERVICES:
        reason = None
        if not 6 <= dt.datetime.now(KST).hour < 19:
            reason = {'code': 'outside_api_window', 'message': '식품안전나라 API 제공시간은 06:00–19:00 KST입니다.'}
        else:
            try: return live_call(service, filters, rows, start)
            except APIError as exc:
                network = exc.code == 'http_error' and (exc.message == '연결 오류로 조회하지 못했습니다.' or exc.details.get('http_status') in (408, 429, 500, 502, 503, 504))
                if exc.code != 'quota_exceeded' and not network: raise
                reason = {'code': exc.code, 'message': exc.message, **exc.details}
        result = snapshot(service, filters, rows, start)
        result['fallback_reason'] = reason
        return result
    return live_call(service, filters, rows, start)


def section(service, filters=None, rows=10, live=False):
    try: return {'ok': True, **call(service, filters, rows, live=live)}
    except APIError as exc:
        return {'ok': False, 'service': service, 'source': _common._context.get('source'),
                'error': {**exc.details, **exc.error()}}


def recipes(keyword, live=False):
    if not live:
        result = snapshot('COOKRCP01', rows=5, keyword=keyword)
        return {'query': keyword, **result, 'complete': True,
                'search_fields': ['RCP_NM', 'RCP_PARTS_DTLS']}
    searches = {field: section('COOKRCP01', {field: keyword}, 5, live=True) for field in ('RCP_NM', 'RCP_PARTS_DTLS')}
    items = {}
    for result in searches.values():
        for row in result.get('items', []): items.setdefault(row['RCP_SEQ'], row)
    selected = list(items.values()) if _common.output_all() else list(items.values())[:5]
    return {'query': keyword, 'retrieval': 'live', 'searches': searches, 'items': selected,
            'returned':len(selected), 'truncated':len(items)-len(selected), 'all_flag':'--all', 'complete': all(x['ok'] for x in searches.values()),
            'note': '메뉴명과 재료를 따로 검색해 합칩니다. 검색별 첫 5건에서 중복을 제외해 기본 5건을 반환합니다. --all은 받은 검색범위의 전체 일치 결과를 표시하며 API 전체 결과를 수집하지 않습니다.'}


def recalls(args):
    return call('I2810' if args.overseas else 'I0490', {}, 20, live=getattr(args, 'live', False))


def supplements(args):
    live = getattr(args, 'live', False)
    recognition = section('I-0040', {'APLC_RAWMTRL_NM': args.name}, 20, live=live)
    individual = section('I-0050', {}, 1000, live=live)
    if individual['ok']:
        rows = individual['items']
        codes = {r['HF_FNCLTY_MTRAL_RCOGN_NO'] for r in recognition.get('items', [])}
        matches = [r for r in rows if args.name in str(r.get('RAWMTRL_NM') or '')
                   or r.get('HF_FNCLTY_MTRAL_RCOGN_NO') in codes]
        selected = matches if _common.output_all() else matches[:20]
        individual.update(items=selected, returned=len(selected), truncated=len(matches)-len(selected), matched=len(matches), scanned=len(rows),
                          search_complete=len(rows) >= individual['totalCount'])
    nutrition = section('I0760', {'HELT_ITM_GRP_NM': args.name}, 20, live=live)
    return {'query': args.name, 'recognition': recognition, 'individual': individual, 'nutrition': nutrition,
            **({'retrieval': 'snapshot', 'snapshot_date': SNAPSHOT_DATE} if not live else {'retrieval': 'live'}),
            'complete': all(x['ok'] for x in (recognition, individual, nutrition)) and individual.get('search_complete', False),
            'note': ('기준일 2026-10-28 전체 다운로드 자료를 검색했습니다. ' if not live else 'I-0050 첫 1,000건을 검색했습니다. ')
                    + '이름·인정번호로 대조하며 search_complete로 전체 검색 여부를 표시합니다. 인정내용·섭취량·주의사항은 원문입니다.'}


def ingredients(args):
    """Processed-food raw materials for one product name (C002, live only)."""
    rows = args.rows
    result = call('C002', {'PRDLST_NM': args.name}, rows, 1)
    items = result['items'] if _common.output_all() else result['items'][:rows]
    return {**result, 'query': args.name, 'items': items, 'returned': len(items),
            'total_count_basis': result.get('total_count_basis'),
            'note': '제품명은 포함 검색입니다. 원재료는 RAWMTRL_NM에 쉼표로 구분된 원문 그대로 들어 있습니다 '
                    '(함량·배합비는 제공하지 않습니다). 필터를 주면 total_count는 요청 구간 수이며 전체 일치 수가 아닙니다.'}


def build_parser():
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    cmd = sub.add_parser('call'); cmd.add_argument('service'); cmd.add_argument('--param', action='append', default=[])
    cmd.add_argument('--rows', type=int, default=10); cmd.add_argument('--start', type=int, default=1)
    cmd.add_argument('--live', action='store_true', help='force API, without snapshot fallback')
    recipe = sub.add_parser('recipes'); recipe.add_argument('keyword'); recipe.add_argument('--live', action='store_true')
    health = sub.add_parser('health'); health.add_argument('name'); health.add_argument('--live', action='store_true')
    recall = sub.add_parser('recalls'); recall.add_argument('--overseas', action='store_true'); recall.add_argument('--live', action='store_true')
    ingredients_cmd = sub.add_parser('ingredients', help='가공식품 원재료를 제품명으로 조회 (C002)')
    ingredients_cmd.add_argument('name'); ingredients_cmd.add_argument('--rows', type=int, default=20)
    sub.add_parser('services', help='이 도구가 제공하는 서비스 목록')
    return parser


def main():
    args = build_parser().parse_args()
    if args.command == 'recipes': return recipes(args.keyword, args.live)
    if args.command == 'health': return supplements(args)
    if args.command == 'recalls': return recalls(args)
    if args.command == 'ingredients': return ingredients(args)
    if args.command == 'services': return {'services': known_services()}
    op = next((o for o in operation_registry('foodsafety')['endpoints'] if o['id'] == args.service), {})
    return call(args.service, param_pairs(args.param) if args.param else op.get('sample', {}), args.rows, args.start, args.live)


if __name__ == '__main__': raise SystemExit(run('foodsafety', main))
