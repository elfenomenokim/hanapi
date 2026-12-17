"""Seoul realtime subway arrivals and train positions with the subway-specific key."""
import urllib.parse
from _common import APIError, credential, context, fetch_json
import _common

SOURCE = 'http://swopenapi.seoul.go.kr/api/subway/'
GUIDE = 'https://data.seoul.go.kr/dataList/datasetView.do?infId=OA-12764&serviceKind=1&srvType=A'
LINES = {**{str(1000 + n): str(n) + '호선' for n in range(1, 10)},
         '1061': '중앙선', '1063': '경의중앙선', '1065': '공항철도', '1067': '경춘선',
         '1075': '수인분당선', '1077': '신분당선', '1081': '경강선',
         '1092': '우이신설선', '1032': 'GTX-A'}


def line_name(value):
    value = value.strip()
    aliases = {'분당선': '수인분당선', '수인분당': '수인분당선', 'GTXA': 'GTX-A', 'GTX-A선': 'GTX-A'}
    if value in LINES: return LINES[value]
    if value in aliases: return aliases[value]
    matches = [name for name in LINES.values() if value in (name, name.removesuffix('선'))]
    if len(matches) != 1:
        raise APIError('invalid_params', '지원하는 노선명 또는 노선 ID를 지정하세요.', lines=LINES)
    return matches[0]


def call(operation, params, rows=100, page=1):
    if operation not in ('realtimeStationArrival', 'realtimePosition'):
        raise APIError('not_found', '등록되지 않은 서울 지하철 서비스입니다.')
    if not 1 <= int(rows) <= 1000 or int(page) < 1: raise ValueError('range')
    field = 'station' if operation == 'realtimeStationArrival' else 'line'
    value = str(params.get(field) or '').strip()
    if field == 'station': value = value.removesuffix('역').strip()
    else: value = line_name(value)
    if not value: raise APIError('missing_params', '역명 또는 노선명이 필요합니다.')
    guide = GUIDE.replace('OA-12764', 'OA-12601') if field == 'line' else GUIDE
    context(source=guide, action=guide, license='KOGL-1: attribution')
    key = credential('SEOUL_SUBWAY_REALTIME_KEY')
    # Subway end index is exclusive: 0/1 yields one row; 0/0 is no data.
    start = (int(page) - 1) * int(rows); end = start + int(rows)
    url = SOURCE + urllib.parse.quote(key, safe='') + '/json/' + operation + '/' + str(start) + '/' + str(end) + '/' + urllib.parse.quote(value, safe='')
    payload = fetch_json(url)
    status = payload.get('errorMessage') or payload.get('RESULT') or payload
    code = str(status.get('code') or status.get('CODE') or '')
    if code not in ('INFO-000', 'INFO-200'):
        raise APIError('auth_error' if code == 'INFO-100' else 'http_error',
                       '서울 지하철 ' + code + ': ' + str(status.get('message') or status.get('MESSAGE') or ''), resultCode=code)
    items = payload.get('realtimeArrivalList' if field == 'station' else 'realtimePositionList') or []
    if not isinstance(items, list): raise APIError('http_error', '서울 지하철 응답 목록을 확인하세요.')
    for row in items: row['line_name'] = LINES.get(str(row.get('subwayId')), row.get('subwayNm'))
    return {'items': items, 'returned': len(items), 'totalCount': status.get('total', len(items)),
            'resultCode': code, 'request': {field: value, 'start': start, 'end': end},
            'source': _common._context.get('source'), 'attribution': '서울특별시 TOPIS',
            'quota': {'requests_per_day': 1000, 'scope': 'shared realtime subway key'}}


def arrival(args):
    selected = line_name(args.line) if args.line else None
    result = call('realtimeStationArrival', {'station': args.station})
    rows = [r for r in result['items'] if not selected or r.get('line_name') == selected]
    groups = {}
    for row in rows:
        try: seconds = int(row.get('barvlDt') or 0)
        except (ValueError, TypeError): seconds = 0
        row.update(arrival_message=row.get('arvlMsg2'), arrival_seconds=seconds if seconds > 0 else None)
        key = (row.get('line_name'), row.get('updnLine'))
        groups.setdefault(key, []).append(row)
    return {**result, 'items': rows, 'matched': len(rows), 'line_filter': selected,
            'groups': [{'line': line, 'direction': direction, 'arrivals': values}
                       for (line, direction), values in groups.items()],
            'note': '역 이름 끝의 역을 제거합니다. arvlMsg2와 정보생성시각 recptnDt는 원문이며 barvlDt가 양수일 때만 초를 표시합니다. null은 즉시 도착 또는 운행 없음의 확인이 아닙니다.'}


def position(args):
    result = call('realtimePosition', {'line': args.line})
    for row in result['items']:
        row['status_label'] = {'0': '진입', '1': '도착', '2': '출발', '3': '전역출발'}.get(str(row.get('trainSttus')))
    return result
