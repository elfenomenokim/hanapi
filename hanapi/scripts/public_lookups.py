"""Named exam, bus and healthcare lookups over registered public operations."""
import datetime as dt
import html
import re
import _common
from _common import APIError, fetch
from krdata import data_call, datasets, decode

MAFRA_RECIPES = {
    'basic': ('Grid_20150827000000000226_1', '20150827000000000464'),
    'ingredients': ('Grid_20150827000000000227_1', '20150827000000000465'),
    'steps': ('Grid_20150827000000000228_1', '20150827000000000466')}


def call(group, operation, params, rows=20):
    result = data_call(group, operation, params, rows, 1)
    return {**result, 'source': _common._context.get('source'), 'license': _common._context.get('license')}


def section(group, operation, params, rows=20):
    try:
        return {'ok': True, **call(group, operation, params, rows)}
    except APIError as exc:
        return {'ok': False, 'source': _common._context.get('source'),
                'error': {**exc.details, **exc.error()}}


def cosmetics_ingredients(args):
    sections = {
        'products': section('COSMETICS_PRODUCTS', 'getRptPrdlstInq01', {'item_name': args.name}, 10),
        'reviewed_products': section('COSMETICS_REVIEW', 'getSrngPrdlstInq05', {'item_name': args.name}, 10),
        'ingredients': section('COSMETICS_INGREDIENTS', 'getCsmtcsIngdCpntInfoService01', {'INGR_KOR_NAME': args.name}, 10),
        'toxicity': section('INGREDIENT_TOXICITY', 'getSummaryInfo', {'NM_KOR': args.name}, 10)}
    for key, fields in [('ingredients', ('INGR_KOR_NAME',)), ('toxicity', ('NM_KOR',))]:
        rows = sections[key].get('items', [])
        for row in rows:
            name = next((str(row.get(f) or '') for f in fields if row.get(f)), '')
            row['name_match'] = 'exact' if name.strip() == args.name.strip() else 'substring' if args.name in name else 'provider_related'
        rows.sort(key=lambda r: r['name_match'] != 'exact')
    return {'query': args.name, 'sections': sections,
            'complete': all(s['ok'] for s in sections.values()),
            'composition_available': False,
            'note': '제품 조회 자료에는 전성분표가 없습니다. 성분·독성은 입력한 성분명으로 별도 조회하며 제품 성분으로 추정하지 않습니다. 성분명으로 다시 조회하세요.'}


def recipes(args):
    import foodsafety
    mushrooms = section('MUSHROOM_RECIPES', 'selectMsrFoodList', {}, 1000)
    if mushrooms['ok']:
        rows = list(mushrooms['items']); page = 1
        while len(rows) < int(mushrooms['totalCount'] or 0):
            page += 1
            more = data_call('MUSHROOM_RECIPES', 'selectMsrFoodList', {}, 1000, page)
            if not more['items']: raise APIError('http_error', '버섯요리법 목록을 모두 받지 못했습니다.')
            rows.extend(more['items'])
        matches = [r for r in rows if args.keyword in str(r.get('fdNm') or '')]
        mushrooms.update(items=matches if _common.output_all() else matches[:5], matched=len(matches),
                         truncated=0 if _common.output_all() else max(0,len(matches)-5), all_flag='--all', search_complete=True)
        mushrooms['details'] = [section('MUSHROOM_RECIPES', 'selectMsrFoodView', {'indxxId': row['indxxId']}, 1)
                                for row in mushrooms['items'][:5] if row.get('indxxId')]
    grain = section('GRAIN_RECIPES', 'ourMultigrainWellbeingRecipeLst', {'foodNm': args.keyword}, 5)
    # The MAFRA name parameter is exact-match; KEYWORD needs local substring search.
    mafra = mafra_section('basic', {}, 1000)
    if mafra['ok']:
        rows = mafra['items']
        matches = [r for r in rows if args.keyword in str(r.get('RECIPE_NM_KO') or '')]
        mafra.update(items=matches if _common.output_all() else matches[:5], matched=len(matches),
                     truncated=0 if _common.output_all() else max(0,len(matches)-5), all_flag='--all',
                     search_complete=len(rows) >= int(mafra['totalCount'] or 0))
        mafra['details'] = [
            {'recipe_id': row['RECIPE_ID'],
             'ingredients': mafra_section('ingredients', {'RECIPE_ID': row['RECIPE_ID']}, 100),
             'steps': mafra_section('steps', {'RECIPE_ID': row['RECIPE_ID']}, 100)}
            for row in mafra['items'][:5] if row.get('RECIPE_ID')]
    food_safety = foodsafety.recipes(args.keyword, live=getattr(args, 'live', False))
    return {'query': args.keyword, 'mushrooms': mushrooms, 'grains': grain,
            'mafra': mafra, 'foodsafety': food_safety,
            'complete': mushrooms['ok'] and grain['ok'] and mafra['ok'] and mafra.get('search_complete', False) and food_safety['complete']
                        and all(x['ok'] for x in mushrooms.get('details', []))
                        and all(d['ingredients']['ok'] and d['steps']['ok'] for d in mafra.get('details', [])),
            'note': '각 제공기관의 요리명 검색 결과입니다. 최대 5건씩 반환하며 원문 재료·조리법과 출처를 보존합니다.'}


def mafra_call(kind, params, rows=5):
    grid, data_id = MAFRA_RECIPES[kind]
    guide = 'https://data.mafra.go.kr/opendata/data/indexOpenDataDetail.do?data_id=' + data_id
    _common.context(action=guide, source=guide, license=None)
    key = _common.credential('MAFRA_API_KEY')
    # These exact IP/port/grid routes are still published on the current portal pages.
    url = 'http://211.237.50.150:7080/openapi/' + key + '/json/' + grid + '/1/' + str(rows)
    payload = decode(fetch(url, params=params))
    body = payload.get(grid) or {}
    result = body.get('result') or payload.get('result') or {}
    code = str(result.get('code', ''))
    if code != 'INFO-000':
        raise APIError('auth_error' if code == 'INFO-100' else 'not_found' if code == 'INFO-200' else 'http_error',
                       'MAFRA resultCode=' + code + ', ' + str(result.get('message') or ''), resultCode=code)
    values = body.get('row') or []
    return {'items': values if isinstance(values, list) else [values], 'totalCount': body.get('totalCnt'),
            'resultCode': code, 'source': _common._context.get('source'), 'documentation': guide,
            'license': None, 'attribution': '농림수산식품교육문화정보원'}


def mafra_section(kind, params, rows=5):
    try:
        return {'ok': True, **mafra_call(kind, params, rows)}
    except APIError as exc:
        return {'ok': False, 'source': _common._context.get('source'),
                'documentation': 'https://data.mafra.go.kr/opendata/data/indexOpenDataDetail.do?data_id=' + MAFRA_RECIPES[kind][1],
                'error': {**exc.details, **exc.error()}}


def dur(args):
    record = next(r for r in datasets() if r['group'] == 'DUR_INGREDIENTS')
    sections = {}
    for op in record['operations']:
        name = 'ingrKorName' if op['name'] == 'getUsjntTabooInfoList02' else 'ingrName'
        sections[op['name']] = {'title': op['title_ko'], **section('DUR_INGREDIENTS', op['name'], {name: args.name})}
    sections['ingredient_effect'] = section('DRUG_INGREDIENT_EFFECT', 'getMajorCmpnNmCdList', {'gnlNm': args.name})
    return {'query': args.name, 'sections': sections, 'complete': all(s['ok'] for s in sections.values()),
            'note': 'DUR 성분명 검색입니다. 상품명에서 성분을 추정하지 않습니다. 결과가 없거나 첫 페이지에 없다는 것은 안전 또는 금기 없음의 확인이 아닙니다.'}


def ev_chargers(args):
    codes = {'서울': '11', '부산': '26', '대구': '27', '인천': '28', '광주': '29', '대전': '30',
             '울산': '31', '세종': '36', '경기': '41', '강원': '51', '충북': '43', '충남': '44',
             '전북': '52', '전남': '46', '경북': '47', '경남': '48', '제주': '50'}
    code = args.area if args.area in codes.values() else codes.get(args.area)
    if code is None:
        raise APIError('invalid_params', '--area에 시도 약칭 또는 2자리 행정구역코드를 지정하세요.', areas=codes)
    return {'area_code': code, **call('EV_CHARGERS', 'getChargerInfo', {'zcode': code}, 100),
            'note': '첫 100개 충전기입니다. 충전소·충전기 ID와 상태갱신일시, 이용시간, 이용제한을 함께 확인하세요.'}


def tour(args):
    return call('TOUR_KOR', 'searchKeyword2', {'keyword': args.keyword, 'MobileOS': 'ETC',
                                            'MobileApp': 'hanapi', '_type': 'json'})


def festivals(args):
    begin = args.begin or dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    dt.date.fromisoformat(begin)
    if args.end: dt.date.fromisoformat(args.end)
    if args.end and begin > args.end: raise APIError('invalid_params', '--from은 --to보다 늦을 수 없습니다.')
    params = {'eventStartDate':begin.replace('-', '')}
    result = call('TOUR_KOR', 'searchFestival2', params, 100)
    rows = list(result['items']); page = 1
    total = int(result['totalCount'] or 0)
    while len(rows) < total:
        page += 1
        more = data_call('TOUR_KOR', 'searchFestival2', params, 100, page)
        if not more['items']: break
        rows.extend(more['items'])
    matches = []
    end = args.end.replace('-', '') if args.end else None
    for row in rows:
        address = str(row.get('addr1') or '').split()
        if args.region and (not address or not address[0].startswith(args.region)): continue
        if args.city and not any(args.city == token or args.city + suffix == token
                                 for token in address[1:4] for suffix in ('시', '군', '구')): continue
        starts, ends = str(row.get('eventstartdate') or ''), str(row.get('eventenddate') or '')
        if ends and ends < params['eventStartDate']: continue
        if end and starts and starts > end: continue
        matches.append(row)
    matches.sort(key=lambda r: (str(r.get('eventstartdate') or ''), str(r.get('title') or '')))
    return {**result, 'items':matches, 'returned':len(matches), 'matched':len(matches),
            'totalCount':total, 'scanned':len(rows), 'pages':page, 'search_complete':len(rows)>=total,
            'filters':{'region':args.region,'city':args.city,'from':begin,'to':args.end},
            'note':f"TourAPI 전국 행사 {len(rows)}건을 검색한 뒤 주소·행사기간으로 필터했습니다. --from 기본값은 오늘 KST이며 --to는 선택입니다. 행사기간·주소·연락처는 원문입니다."}


def market_prices(args):
    import json
    from pathlib import Path
    codes = json.loads((Path(__file__).resolve().parent.parent / 'specs/kamis_codes.json').read_text())
    entries = codes['items']
    if args.item.isdigit():
        selected = [r for r in entries if r['itemcode'] == args.item]
    else:
        selected = [r for r in entries if args.item == r['itemname'] or args.item == r['kindname']]
        if not selected:
            selected = [r for r in entries if args.item in r['itemname'] or args.item in (r['kindname'] or '')]
    if not selected:
        raise APIError('not_found', 'KAMIS 공식 품목·품종 코드표에 없는 항목입니다: ' + args.item,
                       lookup_source=codes['source'])
    if len({r['itemname'] for r in selected}) > 1:
        return {'selection_required': True, 'candidates': selected, 'lookup_source': codes['source']}
    rows = []; sources = []; latest_published = None
    region_code = None
    if args.region:
        region = [r for r in codes['regions'] if args.region in (r['code'], r['name'])]
        if len(region) != 1:
            raise APIError('selection_required', 'KAMIS 지역명 또는 코드를 정확히 지정하세요.', candidates=codes['regions'])
        region_code = region[0]['code']
    for category, item in sorted({(r['itemcategorycode'], r['itemcode']) for r in selected}):
        kinds = {r['kindcode'] for r in selected if r['itemcode'] == item and r['kindcode']}
        params = {'cond[se_cd::EQ]': '01', 'cond[ctgry_cd::EQ]': category,
                  'cond[item_cd::EQ]': item, 'returnType': 'JSON'}
        if len(kinds) == 1: params['cond[vrty_cd::EQ]'] = next(iter(kinds))
        result = call('KAMIS_RECENT', 'price', params, 1000); sources.append(result['source'])
        found = result['items']
        if kinds: found = [r for r in found if r.get('vrty_cd') in kinds]
        dates = [r['exmn_ymd'] for r in found]
        if args.region or not found:
            if dates: latest = max(dates)
            else:
                if latest_published is None:
                    current = call('KAMIS_RECENT', 'price', {'cond[se_cd::EQ]': '01', 'returnType': 'JSON'}, 1000)
                    sources.append(current['source'])
                    latest_published = max((r['exmn_ymd'] for r in current['items']), default='')
                latest = latest_published
            if not latest: continue
            params.update({'cond[exmn_ymd::GTE]': latest, 'cond[exmn_ymd::LTE]': latest})
            if region_code: params['cond[sgg_cd::EQ]'] = region_code
            result = call('KAMIS_DAILY', 'price', params, 1000); sources.append(result['source']); found = result['items']
            if kinds: found = [r for r in found if r.get('vrty_cd') in kinds]
            national = [r for r in found if r.get('sgg_cd') == '1000']
            if not args.region and national: found = national
        rows.extend(found)
    if rows:
        latest = max(r['exmn_ymd'] for r in rows)
        rows = [r for r in rows if r['exmn_ymd'] == latest]
    for row in rows:
        row['retail_price'] = {'amount': row.get('exmn_dd_prc'), 'unit': row.get('unit'), 'unit_size': row.get('unit_sz'),
                               'previous_day': row.get('dd1_bfr_prc'), 'one_week_ago': row.get('ww1_bfr_prc'),
                               'one_month_ago': row.get('mm1_bfr_prc')}
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime('%Y%m%d')
    return {'query': args.item, 'region': args.region, 'resolved_codes': selected, 'lookup_source': codes['source'],
            'requested_date': today, 'survey_dates': sorted({str(r['exmn_ymd']) for r in rows}),
            'is_today': bool(rows) and all(str(r['exmn_ymd']) == today for r in rows),
            'items': rows, 'matched': len(rows), 'sources': sources,
            'availability': 'available' if rows else 'no_published_price',
            'note': '공식 품목·품종 코드를 조회한 최근 조사일 소매가격입니다. 단위·등급·품종·비교가격을 보존하며 없는 항목이나 가격은 0원으로 바꾸지 않습니다.'}


def exam_lookup(name):
    sources = []
    for kind in ('T', 'S'):
        raw = fetch('https://www.q-net.or.kr/crf005.do', params={
            'id': 'crf00501p01s01', 'gSite': 'Q', 'gId': '', 'jmNm': name,
            'qualgbCd': kind, 'jmCd': ''}).decode('utf-8', errors='replace')
        sources.append(_common._context['source'])
        pairs = re.findall(r"setParam\('([^']+)',\s*'([^']+)'", raw)
        choices = [{'code': code, 'name': html.unescape(title), 'kind': kind} for code, title in pairs]
        exact = [c for c in choices if c['name'] == name]
        matches = exact or choices
        if len(matches) == 1:
            import json
            from pathlib import Path
            professional = json.loads((Path(__file__).resolve().parent.parent / 'specs/qnet_professional_codes.json').read_text())['series']
            if matches[0]['name'] in professional:
                matches[0].update(kind='S', series_code=professional[matches[0]['name']])
            return matches[0], sources
        if matches: raise APIError('selection_required', '자격명을 더 정확히 지정하세요.', candidates=matches)
    raise APIError('not_found', 'Q-Net 종목명 검색 결과가 없습니다.', sources=sources)


def exam_events(row, professional=False):
    if row.get('examstartdt'):
        return [{'stage': row.get('description'), 'registration': [row.get('examregstartdt'), row.get('examregenddt')],
                 'exam': [row.get('examstartdt'), row.get('examenddt')],
                 'announcement': [row.get('passstartdt'), row.get('passenddt')]}]
    events = []
    for prefix, label in [('doc', '필기'), ('prac', '실기')]:
        if row.get(prefix + 'ExamStartDt'):
            events.append({'stage': str(row.get('description') or '') + ('' if professional else ' ' + label),
                           'registration': [row.get(prefix + 'RegStartDt'), row.get(prefix + 'RegEndDt')],
                           'exam': [row.get(prefix + 'ExamStartDt'), row.get(prefix + 'ExamEndDt')],
                           'announcement': [row.get(prefix + 'PassDt'), row.get(prefix + 'PassDt')]})
    return events


def exams(args):
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    years = [str(int(args.year))] if args.year else [str(today.year), str(today.year + 1)]
    selected = None; sources = []
    if args.name: selected, sources = exam_lookup(args.name)
    result = {'selected': selected, 'years': {}, 'sources': sources, 'sections': {}}
    professional = None
    if selected and selected.get('series_code'):
        professional = section('QUAL_PROFESSIONAL_SCHEDULE', 'getList', {'seriesCd': selected['series_code']}, 100)
        if not professional['ok'] and str(professional.get('error', {}).get('resultCode')) == '99':
            professional = section('QUAL_PROFESSIONAL_SCHEDULE', 'getList', {'seriesCd': selected['series_code']}, 100)
            professional['attempts'] = 2
        professional['availability'] = 'available' if professional['ok'] else 'provider_error'
        result['sections']['professional_schedule'] = professional
    for year in years:
        matches = [r for r in (professional or {}).get('items', []) if str(r.get('description', '')).startswith(year)]
        if matches:
            schedule = {**professional, 'items': matches, 'totalCount': len(matches)}
        else:
            params = {'implYy': year, 'dataFormat': 'json'}
            if selected: params.update(jmCd=selected['code'], qualgbCd=selected['kind'])
            schedule = section('QUAL_EXAM_SCHEDULE', 'getQualExamSchdList', params, 50)
        schedule['events'] = [event for row in schedule.get('items', []) for event in exam_events(row, bool(selected and selected['kind'] == 'S'))]
        schedule['availability'] = 'provider_error' if not schedule['ok'] else 'available' if schedule.get('items') else 'not_available_in_provider_response'
        result['years'][year] = schedule
    result['year'] = years[0]
    result['sections']['schedule'] = result['years'][years[0]]
    if selected: result['sections']['qualification'] = section('QUALIFICATION_INFO', 'getList', {'jmCd': selected['code']})
    result['complete'] = all(s['ok'] for s in result['years'].values()) and all(s['ok'] for s in result['sections'].values())
    result['note'] = '국가전문자격 15003027은 seriesCd만 받으며 연도 인자가 없습니다. 회차 설명의 시행연도로 구분하고, 없는 연도는 implYy를 받는15074408도 조회합니다. 발표기간이 다음 해에 끝나도 다음 해 시험으로 옮기지 않습니다.'
    return result


def bus_lookup(args):
    group, operation = ('GG_BUS_STATIONS', 'getBusStationListv2') if args.command == 'bus-stations' else ('GG_BUS_ROUTES', 'getBusRouteListv2')
    return call(group, operation, {'keyword': args.keyword, 'format': 'json'})


def bus_output(result):
    fetched_at = result.get('fetched_at') or dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec='seconds')
    result['fetched_at'] = fetched_at
    result['note'] += ' fetched_at은 조회시각(KST)이며 제공기관의 updated_at과 구분합니다.'
    if _common.output_all():
        for station in result.get('stations',[]): station['fetched_at'] = fetched_at
        return result
    for station in result.get('stations', []):
        routes = station.get('routes', [])
        arrivals = station.get('arrivals', [])
        grouped = {}
        for row in [*routes, *arrivals]:
            rid = str(row.get('routeId') or row.get('busRouteId') or '')
            route = grouped.setdefault(rid, {'name':row.get('routeName') or row.get('rtNm'), 'directions':{}})
            order = str(row.get('staOrder') or row.get('staOrd') or '')
            destination = row.get('routeDestName') or row.get('dir')
            key = order+':'+str(row.get('routeDestId') or '')
            direction = route['directions'].setdefault(key, {'station_order':order, 'destination':destination, 'fetched_at':fetched_at, 'arrivals':[]})
            if destination: direction['destination'] = destination
        for row in arrivals:
            rid = str(row.get('routeId') or row.get('busRouteId') or '')
            key = str(row.get('staOrder') or row.get('staOrd') or '')+':'+str(row.get('routeDestId') or '')
            grouped[rid]['directions'][key]['arrivals'].append({
                'first_minutes':row.get('predictTime1'), 'second_minutes':row.get('predictTime2'),
                'first_message':row.get('arrmsg1'), 'second_message':row.get('arrmsg2'),
                'first_stops_away':row.get('locationNo1'), 'second_stops_away':row.get('locationNo2'),
                'flag':row.get('flag'), 'updated_at':row.get('mkTm') or row.get('repTm1'), 'fetched_at':fetched_at})
        station.update(routes=grouped, route_count=len(grouped), route_records=len(routes), arrival_records=len(arrivals))
        station.pop('arrivals',None)
    result['note'] += ' 기본 출력은 모든 노선을 ID별로 묶으며 경유순번·방향을 구분합니다. --all은 전체 원문행입니다.'
    return result


def bus_arrival(args):
    sources = []; seoul_paths = {}
    if args.station.isdigit() and len(args.station) >= 9:
        stations = [{'stationId': args.station}]
    else:
        try:
            found = call('GG_BUS_STATIONS', 'getBusStationListv2', {'keyword': args.station, 'format': 'json'})
        except APIError as exc:
            if exc.code != 'not_found' or not args.route: raise
            import seoul_bus
            found = seoul_bus.stops_on_route(args.station, args.route)
            seoul_paths = found['route_paths']
        sources.extend(found.get('lookup_sources', [found['source']])); stations = found['items']
        exact = [s for s in stations if s.get('stationName') == args.station]
        if exact: stations = exact
        if not stations: raise APIError('not_found', '정류소 검색 결과가 없습니다.')
        if len(stations) > 1 and not args.toward:
            return {'selection_required': True, 'stations': stations, 'sources': sources,
                    'action': '--station 정류소ID 또는 --toward 경유지명을 지정하세요.'}
    import seoul_bus
    seoul_stations = [s for s in stations if seoul_bus.is_seoul(s)]
    if seoul_stations:
        if len(seoul_stations) != len(stations):
            return {'selection_required': True, 'stations': stations,
                    'action': '서울·경기 정류소가 함께 검색되었습니다. 정류소ID로 지정하세요.'}
        result = seoul_bus.arrivals(args, seoul_stations, seoul_paths)
        result['sources'] = sources + result['sources']
        return bus_output(result)
    results = []; checks = []
    for station in stations:
        sid = str(station['stationId'])
        routes = call('GG_BUS_STATIONS', 'getBusStationViaRouteListv2', {'stationId': sid, 'format': 'json'})
        sources.append(routes['source'])
        choices = routes['items']
        if args.route: choices = [r for r in choices if str(r.get('routeId')) == args.route or str(r.get('routeName')) == args.route]
        selected = []
        for route in choices:
            rid = str(route['routeId'])
            if args.toward:
                try:
                    path = call('GG_BUS_ROUTES', 'getBusRouteStationListv2', {'routeId': rid, 'format': 'json'})
                    sources.append(path['source']); stops = path['items']
                    current = [int(s['stationSeq']) for s in stops if str(s.get('stationId')) == sid]
                    targets = [int(s['stationSeq']) for s in stops if args.toward in s.get('stationName', '') and not re.search(r'미정차|가상|\(경유\)', s.get('stationName', ''))]
                    turns = [int(s['stationSeq']) for s in stops if s.get('turnYn') == 'Y']
                    ahead = any(a < b and not any(a < turn < b for turn in turns) for a in current for b in targets)
                    if not ahead: continue
                except APIError as exc:
                    checks.append({'stationId': sid, 'routeId': rid, 'source': _common._context.get('source'),
                                   'error': exc.error()})
                    continue
            selected.append(route)
        if (args.route or args.toward) and not selected: continue
        arrivals = call('GG_BUS_ARRIVAL', 'getBusArrivalListv2', {'stationId': sid, 'format': 'json'})
        sources.append(arrivals['source'])
        allowed = {str(r['routeId']) for r in selected}
        values = [r for r in arrivals['items'] if str(r.get('routeId')) in allowed] if args.route or args.toward else arrivals['items']
        results.append({'station': station, 'routes': selected, 'arrivals': values, 'source': arrivals['source']})
    return bus_output({'stations': results, 'toward': args.toward, 'sources': sources, 'route_errors': checks,
            'matched_stations': len(results), 'note': 'toward는 해당 정류소 이후 회차점 이전의 노선 경유지명으로 판별합니다. 도착예정 값과 정보시각은 제공기관 원문입니다.'})


def hospitals(args):
    params = {}; sources = []
    if args.name: params['yadmNm'] = args.name
    department = None
    if args.department:
        lookup = call('HIRA_CODES', 'getMdlrtSbjectCodeList', {}, 1000); sources.append(lookup['source'])
        matches = [r for r in lookup['items'] if args.department in (str(r.get('dgsbjtCd')), r.get('dgsbjtCdNm'))]
        if len(matches) != 1:
            raise APIError('selection_required', '진료과목명 또는 코드를 정확히 지정하세요.', candidates=lookup['items'])
        department = {'code': matches[0]['dgsbjtCd'], 'name': matches[0]['dgsbjtCdNm'], 'basis': 'provider query filter'}
        params['dgsbjtCd'] = department['code']
    if args.region:
        if args.region.isdigit(): params['sidoCd'] = args.region
        else:
            lookup = call('HIRA_CODES', 'getAddrCodeList', {'addrTp': '1'}, 1000); sources.append(lookup['source'])
            matches = [r for r in lookup['items'] if args.region in r['addrCdNm'] or r['addrCdNm'] in args.region]
            if len(matches) != 1: raise APIError('selection_required', '시도를 정확히 지정하세요.', candidates=lookup['items'])
            params['sidoCd'] = matches[0]['addrCd']
    cities = [None]
    if args.city:
        if args.city.isdigit(): cities = [args.city]
        else:
            query = {'addrTp': '2'}
            if params.get('sidoCd'): query['sidoCd'] = params['sidoCd']
            lookup = call('HIRA_CODES', 'getAddrCodeList', query, 1000); sources.append(lookup['source'])
            norm = lambda v: re.sub(r'\s+|시', '', v)
            exact = [r for r in lookup['items'] if norm(args.city) == norm(r['addrCdNm'])]
            matches = exact or [r for r in lookup['items'] if norm(args.city) in norm(r['addrCdNm'])]
            if not matches or len(exact) > 1:
                raise APIError('selection_required', '시도와 시군구를 더 정확히 지정하세요.', candidates=matches or lookup['items'])
            cities = [r['addrCd'] for r in matches]
    rows = []; total = 0; queries = []
    for city in cities:
        query = {**params, **({'sgguCd': city} if city else {})}
        result = call('HIRA_HOSPITALS', 'getHospBasisList', query, 1000 if department else args.rows)
        sources.append(result['source']); queries.append(query); total += int(result['totalCount'] or 0); rows.extend(result['items'])
    scanned = len(rows)
    if department:
        rows.sort(key=lambda r: (department['name'] not in str(r.get('yadmNm') or ''), r.get('clCd') != '31', str(r.get('yadmNm') or '')))
    shown = rows if _common.output_all() else rows[:args.rows]
    truncated = len(rows)-len(shown); rows = shown
    for row in rows:
        row.update(hospital_name=row.get('yadmNm'), address=row.get('addr'), phone=row.get('telno'), department=department)
    return {'items': rows, 'totalCount': total, 'scanned': scanned, 'truncated':truncated, 'all_flag':'--all', 'search_complete': scanned >= total, 'queries': queries, 'sources': sources,
            'note': 'HIRA 자체 주소·진료과 코드로 조회합니다. department는 조회조건이며 병원의 전체 진료과 목록을 뜻하지 않습니다. ykiho와 원문 필드를 보존합니다.'}


def nonpay(args):
    if args.codes:
        return call('HIRA_NONCOVERED_FEES', 'getNonPaymentItemCodeList2', {}, args.rows)
    if args.hospital:
        return call('HIRA_NONCOVERED_FEES', 'getNonPaymentItemHospDtlList', {'ykiho': args.hospital}, args.rows)
    if not args.item: raise APIError('missing_params', '--item 항목코드 또는 --codes/--hospital ykiho가 필요합니다.')
    params = {'itemCd': args.item}
    for name, value in [('sidoCd', args.region), ('sgguCd', args.city), ('yadmNm', args.name)]:
        if value: params[name] = value
    result = call('HIRA_NONCOVERED_FEES', 'getNonPaymentItemHospList2', params, args.rows)
    result['note'] = '동일 비급여 항목의 병원별 제공가격 원문입니다. 연도·최저/최고가격·진료범위를 함께 비교하세요. 실제 청구액을 보장하지 않습니다.'
    return result
