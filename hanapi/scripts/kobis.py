#!/usr/bin/env python3
"""KOBIS box office and unambiguous movie detail lookup."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import datetime as dt
import _common
from _common import APIError, Parser, credential, context, fetch_json, operation_registry, operation_params, param_pairs, run

ATTRIBUTION = '출처: 영화진흥위원회 KOBIS'
KST = dt.timezone(dt.timedelta(hours=9))


def call(endpoint, params):
    spec = operation_registry('kobis')
    op = next((o for o in spec['endpoints'] if o['id'] == endpoint), None)
    if op is None: raise APIError('not_found', '등록되지 않은 KOBIS 작업: ' + endpoint)
    params = operation_params(op, params)
    context(source=op['url'], action=spec['spec_url'], license=ATTRIBUTION)
    payload = fetch_json(op['url'], params={'key': credential('KOBIS_API_KEY'), **params})
    if 'faultInfo' in payload:
        fault = payload['faultInfo']
        raise APIError('http_error', 'KOBIS ' + str(fault.get('message') or fault), provider_code=fault.get('errorCode'))
    result = payload.get(op['root'])
    if not isinstance(result, dict): raise APIError('http_error', 'KOBIS 응답 구조를 확인하세요.')
    return {**result, 'source': _common._context.get('source'), 'attribution': ATTRIBUTION}


def movies(args):
    today = dt.datetime.now(KST).date()
    if args.weekly:
        target = today - dt.timedelta(days=(today.weekday() + 1) % 7 or 7)
        params = {'targetDt': target.strftime('%Y%m%d'), 'weekGb': '0'}
        endpoint = 'searchWeeklyBoxOfficeList'
    else:
        target = dt.datetime.strptime(args.date, '%Y%m%d').date() if args.date else today - dt.timedelta(days=1)
        if target >= today: raise APIError('invalid_params', '완료된 날짜(어제 이전)를 지정하세요.')
        params = {'targetDt': target.strftime('%Y%m%d')}; endpoint = 'searchDailyBoxOfficeList'
    return {'request': params, **call(endpoint, params)}


def movie_info(args):
    found = call('searchMovieList', {'movieNm': args.name, 'curPage': '1', 'itemPerPage': '100'})
    movies = found.get('movieList') or []
    exact = [row for row in movies if row.get('movieNm') == args.name]
    matches = exact or movies
    if len(matches) != 1 or int(found.get('totCnt') or 0) > len(movies):
        return {'query': args.name, 'selection_required': bool(matches), 'candidates': matches,
                'totalCount': found.get('totCnt'), 'source': found['source'], 'attribution': ATTRIBUTION}
    details = call('searchMovieInfo', {'movieCd': matches[0]['movieCd']})
    return {'query': args.name, 'selected': matches[0], 'search_source': found['source'], **details}


def build_parser():
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    cmd = sub.add_parser('call'); cmd.add_argument('endpoint'); cmd.add_argument('--param', action='append', default=[])
    return parser


def main():
    args = build_parser().parse_args()
    spec = operation_registry('kobis')
    op = next((o for o in spec['endpoints'] if o['id'] == args.endpoint), {})
    return call(args.endpoint, operation_params(op, param_pairs(args.param) if args.param else None))


if __name__ == '__main__': raise SystemExit(run('kobis', main))
