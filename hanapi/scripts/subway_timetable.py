"""Seoul Metro scheduled departures through the general Seoul API key."""
import re
import seoul
from _common import APIError

DAYS = {'weekday': '1', 'saturday': '2', 'holiday': '3'}
DIRECTIONS = {'up': '1', 'down': '2'}


def line_name(value):
    value = value.strip()
    match = re.fullmatch(r'0?(\d+)호선', value)
    if match: return str(int(match[1]))+'호선'
    return {'경의선': '경의중앙선', '분당선': '수인분당선'}.get(value, value)


def service_seconds(value, after=False):
    match = re.fullmatch(r'(\d{1,2}):([0-5]\d)(?::([0-5]\d))?', value or '')
    if not match or int(match[1]) > 29:
        if after: raise APIError('invalid_params', '--after는 HH:MM 형식입니다. 자정 이후는 24:MM도 사용할 수 있습니다.')
        return None
    hour, minute, second = int(match[1]), int(match[2]), int(match[3] or 0)
    if not after and hour == minute == second == 0: return None
    # A service day continues after midnight. Keep the original provider time.
    if hour < 3: hour += 24
    return hour*3600+minute*60+second


def timetable(args):
    after = service_seconds(args.after, True) if args.after else None
    query = args.station.strip()
    station_name = query.removesuffix('역').strip()
    master = seoul.all_rows('SearchSTNBySubwayLineInfo')
    stations = [r for r in master['items'] if query == str(r.get('STATION_CD'))
                or station_name == str(r.get('STATION_NM') or '').removesuffix('역').strip()]
    if args.line: stations = [r for r in stations if line_name(str(r.get('LINE_NUM') or '')) == line_name(args.line)]
    if not stations:
        candidates = [r for r in master['items'] if station_name in str(r.get('STATION_NM') or '')]
        raise APIError('not_found', '역명·노선에 맞는 서울 역코드가 없습니다.', candidates=candidates, station_source=master['source'])
    directions = [args.direction] if args.direction else ['up', 'down']
    groups = []
    for station in stations:
        for direction in directions:
            result = seoul.all_rows('SearchSTNTimeTableByIDService',
                                   {'station_code':station['STATION_CD'], 'day':DAYS[args.day], 'direction':DIRECTIONS[direction]}, rows=500)
            rows = result['items']
            departures = [r for r in rows if service_seconds(str(r.get('LEFTTIME') or '')) is not None]
            if after is not None: departures = [r for r in departures if service_seconds(str(r.get('LEFTTIME') or '')) >= after]
            departures.sort(key=lambda r: service_seconds(str(r.get('LEFTTIME') or '')))
            if args.last:
                last = {}
                for row in departures: last[str(row.get('DESTSTATION') or row.get('SUBWAYENAME'))] = row
                departures = sorted(last.values(), key=lambda r: service_seconds(str(r.get('LEFTTIME') or '')))
            group = {**result, 'station':station, 'line_name':line_name(station['LINE_NUM']),
                     'direction':direction, 'day':args.day, 'items':departures, 'returned':len(departures),
                     'availability':'available' if rows else 'no_timetable_in_source',
                     'message':None if rows else f"{station['STATION_NM']} ({station['LINE_NUM']}, {station['STATION_CD']})은 이 제공기관 시간표에 자료가 없습니다."}
            if rows and not departures: group['message'] = '시간표는 있으나 지정한 출발시각 조건에 맞는 열차가 없습니다.'
            groups.append(group)
    available = sum(g['availability'] == 'available' for g in groups)
    return {'station_query':args.station, 'day':args.day, 'direction_filter':args.direction or 'both',
            'after':args.after, 'last':args.last, 'station_source':master['source'], 'groups':groups,
            'returned':sum(g['returned'] for g in groups),
            'availability':'available' if available == len(groups) else 'partial' if available else 'no_timetable_in_source',
            'message':None if available else f'{args.station}은 이 제공기관 시간표에 자료가 없습니다.',
            'search_complete':master['search_complete'] and all(g['search_complete'] for g in groups),
            'note':'서울 Metro 제공 시간표이며 실시간 도착정보가 아닙니다. 기본 평일·양방향입니다. --last는 방향·종착역별 마지막 출발을 표시합니다. 24시 이후 표기는 해당 운행일의 다음 날이며 00~02시는 다음 날로 비교합니다. 출발시각 00:00:00은 출발편으로 선택하지 않습니다.'}
