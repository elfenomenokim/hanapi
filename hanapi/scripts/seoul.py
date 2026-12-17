"""Seoul general-key city, reservation, event and public-parking lookups."""
import datetime as dt
import difflib
import json
from pathlib import Path
import re
import urllib.parse
import _common
from _common import APIError, credential, context, fetch_json

ROOT = Path(__file__).resolve().parent.parent
BASE = 'http://openapi.seoul.go.kr:8088/'
KST = dt.timezone(dt.timedelta(hours=9))


def norm(value):
    return re.sub(r'\s+', '', str(value)).casefold()


def resolve_place(value):
    spec = json.loads((ROOT / 'specs/seoul_places.json').read_text())
    query = norm(value)
    places = spec['places']
    exact = [p for p in places if query in (norm(p['name']), norm(p['code']), norm(p['name_en']))]
    matches = exact or [p for p in places if query and query in norm(p['name'])]
    if matches:
        def rank(p):
            name = norm(p['name'])
            return (0 if p in exact else 1 if name == query+'관광특구' else 2 if name == query+'역' else 3, len(name),name)
        ordered = sorted(matches,key=rank)
        return {**ordered[0], 'alternatives':ordered[1:], 'selection_basis':'exact name/code, query+관광특구, query+역, shortest matching official name'}
    candidates = sorted(places, key=lambda p: difflib.SequenceMatcher(None, query, norm(p['name'])).ratio(), reverse=True)[:5]
    raise APIError('not_found', '서울 공식 장소명을 확인하세요.', candidates=candidates, lookup_source=spec['source'])


def call(service, params=None, rows=1000, page=1):
    record = next((r for r in json.loads((ROOT / 'catalog.json').read_text())
                   if r.get('style') == 'seoul-openapi' and any(o['name'] == service for o in r['operations'])), None)
    if record is None: raise APIError('not_found', '등록되지 않은 서울 서비스입니다.')
    rows, page = int(rows), int(page)
    if not 1 <= rows <= 1000 or page < 1: raise ValueError('range')
    params = params or {}
    fields = ['place'] if service in ('citydata', 'citydata_ppltn') else ['station_code', 'day', 'direction'] if service == 'SearchSTNTimeTableByIDService' else []
    if set(params) - set(fields): raise APIError('invalid_params', '서울 서비스 검색 인자를 확인하세요.', fields=fields)
    missing = [field for field in fields if not params.get(field)]
    if missing: raise APIError('missing_params', '서울 서비스의 필수 인자가 없습니다.', missing_params=missing)
    context(source=record['source'], action=record['source'], license=record.get('license'))
    key = credential('SEOUL_OPENAPI_KEY')
    start = (page - 1)*rows + 1; end = start + rows - 1
    segments = [key, 'json', service, str(start), str(end), *[str(params[f]) for f in fields]]
    payload = fetch_json(BASE + '/'.join(urllib.parse.quote(p, safe='') for p in segments))
    body = payload.get(service, payload)
    status = body.get('RESULT', payload.get('RESULT', {})) if isinstance(body, dict) else {}
    code = str(status.get('CODE') or status.get('RESULT.CODE') or '')
    population = payload.get('SeoulRtd.citydata_ppltn') if service == 'citydata_ppltn' else None
    if code not in ('INFO-000', 'INFO-200') and not (population is not None and not code):
        raise APIError('auth_error' if code in ('INFO-100', 'ERROR-300', 'ERROR-301') else 'http_error',
                       '서울 API ' + code + ': ' + str(status.get('MESSAGE') or status.get('RESULT.MESSAGE') or ''), resultCode=code)
    if service == 'citydata':
        items = [payload['CITYDATA']] if isinstance(payload.get('CITYDATA'), dict) else []
    elif population is not None:
        items = population
    else:
        items = body.get('row') or []
    if not isinstance(items, list): raise APIError('http_error', '서울 API 목록 형식을 확인하세요.')
    return {'service': service, 'items': items, 'returned': len(items),
            'totalCount': int(body.get('list_total_count', len(items))), 'resultCode': code or None,
            'source': _common._context.get('source'), 'attribution': '서울특별시',
            'license': record.get('license'), 'range': {'start': start, 'end': end}}


def all_rows(service, params=None, rows=1000):
    result = call(service, params, rows)
    items = list(result['items']); pages = 1
    while len(items) < result['totalCount']:
        pages += 1
        more = call(service, params, rows, page=pages)
        if not more['items']: break
        items.extend(more['items'])
    return {**result, 'items': items, 'scanned': len(items), 'pages': pages,
            'search_complete': len(items) >= result['totalCount']}


def number(value):
    try: return float(value) if str(value).strip() else None
    except (ValueError, TypeError): return None


def parking_row(row, city=False):
    capacity = number(row.get('CPCTY' if city else 'TPKCT'))
    occupied = number(row.get('CUR_PRK_CNT' if city else 'NOW_PRK_VHCL_CNT'))
    realtime = str(row.get('CUR_PRK_YN' if city else 'PRK_STTS_YN')) in ('Y', '1')
    return {'code': row.get('PRK_CD' if city else 'PKLT_CD'), 'name': row.get('PRK_NM' if city else 'PKLT_NM'),
            'address': row.get('ADDRESS' if city else 'ADDR'), 'capacity': capacity,
            'occupancy_available': realtime, 'occupied': occupied if realtime else None,
            'available_spaces': max(0, capacity-occupied) if realtime and capacity is not None and occupied is not None else None,
            'updated_at': row.get('CUR_PRK_TIME' if city else 'NOW_PRK_VHCL_UPDT_TM'),
            'payment': row.get('PAY_YN_NM') or row.get('PAY_YN'),
            'base_fee': row.get('RATES' if city else 'BSC_PRK_CRG'),
            'base_minutes': row.get('TIME_RATES' if city else 'BSC_PRK_HR'),
            'additional_fee': row.get('ADD_RATES' if city else 'ADD_PRK_CRG'),
            'additional_minutes': row.get('ADD_TIME_RATES' if city else 'ADD_PRK_HR')}


def place(args):
    selected = resolve_place(args.name)
    result = call('citydata', {'place': selected['name']}, 5)
    if not result['items']: raise APIError('not_found', '서울 도시데이터 응답에 장소 자료가 없습니다.')
    city = result['items'][0]
    populations = city.get('LIVE_PPLTN_STTS') or []
    population = populations[0] if populations else {}
    road = (city.get('ROAD_TRAFFIC_STTS') or {}).get('AVG_ROAD_DATA') or {}
    park = city.get('PRK_STTS') or []
    return {'place': selected, 'source': result['source'], 'attribution': result['attribution'],
            'crowding': {'level': population.get('AREA_CONGEST_LVL'), 'message': population.get('AREA_CONGEST_MSG'),
                         'population_min': population.get('AREA_PPLTN_MIN'), 'population_max': population.get('AREA_PPLTN_MAX'),
                         'updated_at': population.get('PPLTN_TIME')},
            'weather': city.get('WEATHER_STTS') or [], 'road_summary': road,
            'nearby_parking': [parking_row(r, True) for r in park],
            'note': '공식 장소 영역의 인구 추정 범위와 도로·날씨·인근 주차장 현황입니다. 각 항목의 원문 갱신시각을 확인하세요. 주차현황 미제공 시 잔여면수는 null입니다.'}


def reserve(args):
    service = 'ListPublicReservationSport' if args.kind == '체육' else 'tvYeyakCOllect'
    result = all_rows(service)
    matches = [r for r in result['items'] if (not args.open or r.get('SVCSTATNM') == '접수중')
               and (not args.kind or args.kind in ' '.join(str(r.get(f) or '') for f in ('DIV','MAXCLASSNM','MINCLASSNM')))
               and (not args.keyword or args.keyword in ' '.join(str(r.get(f) or '') for f in ('SVCNM','PLACENM','MINCLASSNM','AREANM')))]
    items = [{'id': r.get('SVCID'), 'category': r.get('DIV') or r.get('MAXCLASSNM'), 'kind': r.get('MINCLASSNM'),
              'status': r.get('SVCSTATNM'), 'name': r.get('SVCNM'), 'payment': r.get('PAYATNM'),
              'place': r.get('PLACENM'), 'gu': r.get('AREANM'), 'target': r.get('USETGTINFO'),
              'registration_start': r.get('RCPTBGNDT'), 'registration_end': r.get('RCPTENDDT'),
              'use_start': r.get('SVCOPNBGNDT'), 'use_end': r.get('SVCOPNENDDT'), 'link': r.get('SVCURL')}
             for r in (matches if _common.output_all() else matches[:20])]
    return {**result, 'items': items, 'returned': len(items), 'matched': len(matches), 'truncated':len(matches)-len(items), 'all_flag':'--all',
            'filters': {'keyword': args.keyword, 'kind': args.kind, 'open': args.open},
            'note': '전체 페이지 검색 후 기본 20건을 반환하며 --all은 전체 일치 결과를 표시합니다. 접수중은 제공기관 상태이며 실제 잔여 예약석을 뜻하지 않습니다. 예약은 각 링크에서 진행합니다.'}


def gu_name(value):
    return value if not value or value.endswith('구') else value+'구'


def events(args):
    today = dt.datetime.now(KST).date()
    if args.weekend:
        saturday = today + dt.timedelta(days=(5-today.weekday()) % 7)
        days = [saturday.isoformat(), (saturday+dt.timedelta(days=1)).isoformat()]
    else:
        day = args.date or today.isoformat()
        dt.date.fromisoformat(day)
        days = [day]
    kinds = {'공연':('공연','연극','뮤지컬','무용','클래식','국악','콘서트','독주','합창','오페라'),
             '전시':('전시','미술'), '교육':('교육','체험','강좌'), '축제':('축제',)}
    gu = gu_name(args.gu)
    result = all_rows('culturalEventInfo')
    matches = []
    for row in result['items']:
        start = str(row.get('STRTDATE') or '').strip()[:10]
        end = str(row.get('END_DATE') or '').strip()[:10]
        if not start or not end:
            dates = re.findall(r'\d{4}-\d{2}-\d{2}', str(row.get('DATE') or ''))
            if len(dates) >= 2: start, end = dates[0], dates[-1]
        if not (start and end and start <= days[-1] and end >= days[0]): continue
        if gu and row.get('GUNAME') != gu: continue
        if args.free and row.get('IS_FREE') != '무료': continue
        if args.kind and not any(word in str(row.get('CODENAME') or '') for word in kinds[args.kind]): continue
        if args.keyword and not any(args.keyword in str(row.get(f) or '') for f in ('TITLE','PLACE','CODENAME')): continue
        matches.append(row)
    # Prefer events that started nearest the selected day over years-old exhibitions.
    matches.sort(key=lambda r: (str(r.get('STRTDATE') or ''), str(r.get('TITLE') or '')), reverse=True)
    items = [{'category': r.get('CODENAME'), 'gu': r.get('GUNAME'), 'title': r.get('TITLE'), 'date': r.get('DATE'),
              'place': r.get('PLACE'), 'target': r.get('USE_TRGT'), 'payment': r.get('IS_FREE'), 'fee': r.get('USE_FEE'),
              'time': r.get('PRO_TIME'), 'link': r.get('HMPG_ADDR') or r.get('ORG_LINK')}
             for r in (matches if _common.output_all() else matches[:20])]
    return {**result, 'items': items, 'returned': len(items), 'matched': len(matches), 'truncated':len(matches)-len(items), 'all_flag':'--all',
            'filters': {'dates':days, 'weekend':args.weekend, 'kind':args.kind, 'gu': gu, 'free': args.free, 'keyword': args.keyword},
            'kind_codes':list(kinds[args.kind]) if args.kind else None,
            'note':'지정일(기본 오늘 KST) 또는 다가오는 토·일 양일 중 행사기간과 겹치는 자료입니다. --weekend는 오늘 이후 첫 토요일부터이며 --kind는 CODENAME 분류로 필터합니다. 전체 페이지 검색 후 기본20건, --all은 전체입니다. 휴관일·회차는 링크에서 확인하세요.'}


def parking(args):
    result = all_rows('GetParkingInfo')
    gu = gu_name(args.gu)
    matches = [r for r in result['items'] if (not gu or re.match(r'^(?:서울(?:특별시)?\s+)?'+re.escape(gu)+r'\s', str(r.get('ADDR') or '')))
               and (not args.name or args.name in str(r.get('PKLT_NM') or '') or args.name in str(r.get('ADDR') or ''))]
    items = [parking_row(r) for r in (matches if _common.output_all() else matches[:20])]
    return {**result, 'items': items, 'returned': len(items), 'matched': len(matches), 'truncated':len(matches)-len(items), 'all_flag':'--all',
            'filters': {'gu': gu, 'name': args.name},
            'note': '시영 공영주차장 자료 중 기본 20건이며 --all은 전체 일치 결과를 표시합니다. PRK_STTS_YN=1인 경우에만 현황·잔여면수를 표시하며 기준시각을 함께 제공합니다.'}


def dispatch(args):
    return {'place': place, 'reserve': reserve, 'events': events, 'parking': parking}[args.action](args)
