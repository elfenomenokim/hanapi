"""Seoul stop arrivals using Seoul IDs discovered by the metropolitan stop search."""
import re
import _common
from _common import APIError
from public_lookups import call


def is_seoul(station):
    if station.get('regionName'): return station['regionName'] == '서울'
    sid = str(station.get('stationId', ''))
    # Seoul borough IDs use 100..124; Gyeonggi IDs can also be nine digits.
    return bool(re.fullmatch(r'\d{9}', sid)) and 100 <= int(sid[:3]) <= 124


def stops_on_route(name, route):
    sources = []
    if route.isdigit() and len(route) == 9:
        choices = [{'busRouteId': route}]
    else:
        found = call('SEOUL_BUS_ROUTES', 'getBusRouteList', {'strSrch': route})
        sources.append(found['source'])
        choices = [r for r in found['items'] if route in (r.get('busRouteNm'), r.get('busRouteAbrv'))]
    if len(choices) != 1: raise APIError('selection_required', '서울 노선명 또는 ID를 정확히 지정하세요.', candidates=choices)
    rid = str(choices[0]['busRouteId'])
    path = call('SEOUL_BUS_ROUTES', 'getStaionsByRouteList', {'busRouteId': rid}, 1000); sources.append(path['source'])
    rows = [r for r in path['items'] if name in r.get('stationNm', '') or name == r.get('arsId')]
    items = [{'stationId': r['station'], 'stationName': r['stationNm'], 'regionName': '서울', 'mobileNo': r.get('arsId')} for r in rows]
    return {'items': items, 'source': path['source'], 'lookup_sources': sources, 'route_paths': {rid: path}}


def arrivals(args, stations, paths=None):
    results = []; sources = []; errors = []; paths = paths or {}
    for station in stations:
        sid = str(station['stationId'])
        try:
            discovery = call('SEOUL_BUS_ARRIVAL', 'getLowArrInfoByStIdList', {'stId': sid})
            sources.append(discovery['source'])
            routes = discovery['items']
            if args.route:
                routes = [r for r in routes if args.route in (str(r.get('busRouteId')), str(r.get('rtNm')), str(r.get('busRouteAbrv')))]
            selected = []; values = []
            for route in routes:
                rid = str(route['busRouteId']); order = str(route['staOrd'])
                if args.toward:
                    if rid not in paths:
                        paths[rid] = call('SEOUL_BUS_ROUTES', 'getStaionsByRouteList', {'busRouteId': rid}, 1000)
                        sources.append(paths[rid]['source'])
                    path = paths[rid]['items']
                    current = [r for r in path if str(r.get('station')) == sid and str(r.get('seq')) == order]
                    targets = [r for r in path if args.toward in r.get('stationNm', '') and not re.search(r'미정차|가상|\(경유\)', r.get('stationNm', ''))]
                    if not any(int(a['seq']) < int(b['seq']) and a.get('direction') == b.get('direction') for a in current for b in targets):
                        continue
                full = call('SEOUL_BUS_ARRIVAL', 'getArrInfoByRouteList', {'stId': sid, 'busRouteId': rid, 'ord': order})
                sources.append(full['source']); selected.append(route); values.extend(full['items'])
            if selected:
                results.append({'station': station, 'region': '서울', 'routes': selected, 'arrivals': values,
                                'source': sources[-1]})
        except APIError as exc:
            errors.append({'stationId': sid, 'source': _common._context.get('source'),
                           'error': exc.error()})
    return {'stations': results, 'toward': args.toward, 'sources': sources, 'route_errors': errors,
            'matched_stations': len(results),
            'note': '수도권 정류소의 지역명과 서울 자치구 ID를 확인하고 서울 API로 조회합니다. 경기 정류소도9자리 ID를 쓸 수 있습니다. 저상 정류소 응답은 노선·순번 발견에만 사용하며 실제 도착정보는 일반 노선별 도착 API입니다. toward는 같은 진행방향의 후속 정류소를 확인합니다.'}
