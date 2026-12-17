#!/usr/bin/env python3
"""ITS road events (accidents, works, weather, controls) from openapi.its.go.kr."""
import datetime as dt
import json
import os as _os
import re
import sys as _sys
import time

_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from _common import APIError, Parser, credential, context, fetch_json, read_cache, write_cache, run

API = 'https://openapi.its.go.kr:9443/eventInfo'
TERMS = 'ITS open API terms apply (openapi.its.go.kr); redistribution terms unverified.'
KST = dt.timezone(dt.timedelta(hours=9))
REGIONS = {
    '서울': (126.76, 37.43, 127.18, 37.70),
    '수도권': (126.70, 37.10, 127.60, 37.95),
    '경기남부': (126.90, 37.00, 127.60, 37.55),
    '용인수지': (127.05, 37.24, 127.13, 37.41),
    '수원': (126.95, 37.22, 127.10, 37.32),
}
EVENTS = ('사고', '공사', '기상', '통제')
DAILY_CAP = 10
CACHE_TTL = 600


def parse_bbox(text):
    try:
        parts = [float(x) for x in str(text).replace(',', ' ').split()]
    except ValueError:
        raise APIError('invalid_params', '--bbox는 MINX,MINY,MAXX,MAXY 숫자 4개여야 합니다.', 'its.py road-events --help')
    if len(parts) != 4:
        raise APIError('invalid_params', '--bbox는 MINX,MINY,MAXX,MAXY 숫자 4개여야 합니다.', 'its.py road-events --help')
    minx, miny, maxx, maxy = parts
    if not (124 <= minx < maxx <= 132 and 33 <= miny < maxy <= 43):
        raise APIError('invalid_params', 'bbox 범위를 확인하세요 (경도 124~132, 위도 33~43, MIN<MAX).', 'its.py road-events --help')
    return (minx, miny, maxx, maxy)


def fmt_ts(raw):
    text = re.sub(r'\D', '', str(raw or ''))
    if len(text) < 12:
        return ''
    try:
        moment = dt.datetime.strptime(text[:12], '%Y%m%d%H%M')
    except ValueError:
        return ''
    return moment.strftime('%Y-%m-%d %H:%M')


def daily_spend():
    today = dt.datetime.now(KST).date().isoformat()
    cached = read_cache('its/daily.json', 86400 * 2) or {}
    if cached.get('date') != today:
        cached = {'date': today, 'count': 0}
    if cached['count'] >= DAILY_CAP:
        raise APIError('quota', 'ITS 일일 호출 상한(road-events 10회)을 넘었습니다. 캐시된 조회를 사용하세요.',
                       '내일 다시 조회하거나 bbox를 좁혀 캐시를 재사용하세요.')
    cached['count'] += 1
    write_cache('its/daily.json', cached)
    return cached['count']


def classify_http_error(status, detail):
    # ITS sends monthly quota exhaustion as HTTP 401, not HTTP 429.
    if status != 401:
        return None
    try:
        payload = json.loads(detail)
    except ValueError:
        return None
    header = payload.get('header') if isinstance(payload, dict) else None
    if not isinstance(header, dict) or str(header.get('resultCode')) != '4001':
        return None
    message = header.get('resultMsg') or header.get('resultMessage') or '월간 API 호출 한도를 초과하였습니다.'
    return APIError('quota', message,
                    'https://www.its.go.kr/ → 인증키 상세정보 → 월 호출 한도 증설',
                    http_status=status, resultCode='4001')


def fetch_box(bbox, *, verify=False):
    key = 'its/road-events-%s.json' % (','.join(f'{v:.5f}' for v in bbox),)
    cached = None if verify else read_cache(key, CACHE_TTL)
    if cached is not None:
        return cached.get('items', []), True
    key_value = credential('ITS_API_KEY')
    if verify:
        daily_spend()  # Verify against the real provider without bypassing the local cap.
    params = {'apiKey': key_value, 'type': 'all', 'eventType': 'all', 'getType': 'json',
              'minX': bbox[0], 'minY': bbox[1], 'maxX': bbox[2], 'maxY': bbox[3]}
    try:
        payload = fetch_json(API, params=params, classify_http_error=classify_http_error)
    except APIError as exc:
        if exc.code in ('auth_error',):
            raise APIError('auth_error', 'ITS API 키를 확인하세요 (ITS_API_KEY).') from None
        raise
    if verify and not isinstance(payload.get('body'), dict):
        header = payload.get('header') or {}
        raise APIError('http_error', header.get('resultMsg') or 'Invalid ITS response.', resultCode=header.get('resultCode'))
    body = (payload or {}).get('body') or {}
    items = body.get('items') or []
    if not verify:
        daily_spend()
        write_cache(key, {'items': items})
    return items, False


def shape(row):
    try:
        lon = float(row.get('coordX'))
        lat = float(row.get('coordY'))
    except (TypeError, ValueError):
        lon = lat = None
    return {
        'event': row.get('eventType'),
        'detail': row.get('eventDetailType'),
        'road': row.get('roadName'),
        'road_no': row.get('roadNo'),
        'direction': row.get('roadDrcType'),
        'message': row.get('message'),
        'start': fmt_ts(row.get('startDate')),
        'end': fmt_ts(row.get('endDate')),
        'lon': lon,
        'lat': lat,
        'lanes_blocked': row.get('lanesBlocked'),
    }


def road_events(args):
    if args.bbox and args.region:
        raise APIError('invalid_params', '--bbox와 --region 중 하나만 지정하세요.', 'its.py road-events --help')
    if args.event and args.event not in EVENTS:
        raise APIError('invalid_params', '--event는 사고/공사/기상/통제 중 하나여야 합니다.', 'its.py road-events --help')
    bbox = parse_bbox(args.bbox) if args.bbox else REGIONS.get(args.region or '수도권')
    if bbox is None:
        raise APIError('invalid_params', '--region은 다음 중 하나여야 합니다: ' + ', '.join(sorted(REGIONS)),
                       'its.py road-events --help')
    if args.rows is not None and not 1 <= args.rows <= 500:
        raise ValueError('rows')
    rows, cached = fetch_box(bbox)
    filtered = [shape(r) for r in rows
                if (not args.event or r.get('eventType') == args.event)
                and (not args.road or args.road in str(r.get('roadName') or ''))]
    limited = filtered[:args.rows or 100]
    context(source=API, license=TERMS)
    return {
        'items': limited,
        'matched': len(filtered),
        'returned': len(limited),
        'scanned': len(rows),
        'cached': cached,
        'cache_ttl_seconds': CACHE_TTL,
        'bbox': {'minX': bbox[0], 'minY': bbox[1], 'maxX': bbox[2], 'maxY': bbox[3]},
        'region': args.region or ('수도권' if not args.bbox else None),
        'filters': {'event': args.event, 'road': args.road},
        'fetched_at': dt.datetime.now(KST).strftime('%Y-%m-%d %H:%M') + ' KST',
        'attribution': '국가교통정보센터 ITS',
        'note': ('돌발·공사·기상·통제 발생 현황입니다. 경로 소요시간(ETA) 예측에는 사용하지 않습니다. '
                 '같은 키를 쓰는 다른 서비스와 한도를 공유합니다. 이 명령은 10분 캐시와 일 10회 상한을 적용합니다.'),
    }


def build_parser():
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    child = sub.add_parser('road-events')
    child.add_argument('--region', help='사전 정의 박스: ' + ', '.join(sorted(REGIONS)) + ' (기본 수도권)')
    child.add_argument('--bbox', help='MINX,MINY,MAXX,MAXY (경도,위도)')
    child.add_argument('--road', help='도로명에 포함된 글자')
    child.add_argument('--event', choices=list(EVENTS), help='사고/공사/기상/통제')
    child.add_argument('--rows', type=int, default=100, help='최대 반환 건수 (기본 100, 최대 500)')
    return parser


def main():
    args = build_parser().parse_args()
    context(command=args.command, license=TERMS)
    if args.command == 'road-events':
        return road_events(args)
    raise APIError('usage_error', '명령 인수를 확인하세요.', action='its.py --help')


if __name__ == '__main__':
    import sys
    sys.exit(run('its', main))
