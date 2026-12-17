#!/usr/bin/env python3
"""Live KOSIS statistics lookup."""
import sys
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from _common import APIError, Parser, credential, context, fetch_json, run


def request(endpoint, key, **params):
    result = fetch_json('https://kosis.kr/openapi/' + endpoint,
                        params={'apiKey': key, 'format': 'json', 'jsonVD': 'Y', **params})
    error = result[0] if isinstance(result, list) and len(result) == 1 else result
    if isinstance(error, dict) and ('err' in error or 'errCd' in error):
        code = str(error.get('err', error.get('errCd', '')))
        raise APIError('auth_error' if code in ('10', '11', '12') else
                       'cell_limit' if code == '31' else
                       'not_found' if code == '30' else 'http_error',
                       error.get('errMsg') or 'KOSIS 요청 조건을 확인하세요.', resultCode=code)
    return result


def metadata(key, org, table):
    result = request('statisticsData.do', key, method='getMeta', type='ITM', orgId=org, tblId=table)
    dimensions, items = {}, []
    for row in result:
        item = {'code': row['ITM_ID'], 'name': row.get('ITM_NM', '')}
        if row.get('OBJ_ID') == 'ITEM':
            items.append(item)
            continue
        number = int(row['OBJ_ID_SN'])
        dim = dimensions.setdefault(number, {'number': number, 'id': row['OBJ_ID'],
                                             'name': row.get('OBJ_NM', ''), 'items': []})
        dim['items'].append(item)
    return {'dimensions': [dimensions[n] for n in sorted(dimensions)], 'items': items}


def norm(value):
    return ''.join(value.split()).casefold()


def select_dimensions(meta, objects, conditions):
    dims = meta['dimensions']
    selected = {d['number']: 'ALL' for d in dims}
    for value in objects:
        number, sep, codes = value.partition('=')
        # Preserve the original single --obj CODE interface for dimension 1.
        if not sep:
            number, codes = '1', value
        if not number.isdigit() or int(number) not in selected:
            raise APIError('invalid_dimension', f'분류 번호를 확인하세요: {number}', dimensions=dims)
        dim = next(d for d in dims if d['number'] == int(number))
        choices = codes.split(',')
        valid = {i['code'] for i in dim['items']}
        if codes != 'ALL' and (not all(choices) or any(c not in valid for c in choices)):
            raise APIError('invalid_dimension', f"{dim['name']} 코드가 없습니다: {codes}", dimension=dim)
        selected[int(number)] = codes
    for condition in conditions:
        name, sep, value = condition.partition('=')
        matches = [d for d in dims if norm(name) in (norm(d['name']), norm(d['id']))]
        if not sep or len(matches) != 1:
            raise APIError('invalid_dimension', f'분류명을 확인하세요: {name}', dimensions=dims)
        dim = matches[0]
        codes = []
        for term in value.split(','):
            exact = [i for i in dim['items'] if norm(term) in (norm(i['name']), norm(i['code']))]
            found = exact or [i for i in dim['items'] if norm(term) and norm(term) in norm(i['name'])]
            if len(found) != 1:
                raise APIError('ambiguous_dimension', f"{dim['name']} 항목을 정확히 지정하세요: {term}",
                               candidates=found or dim['items'])
            codes.append(found[0]['code'])
        selected[dim['number']] = ','.join(codes)
    return selected


def build_parser():
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest='cmd', required=True)
    listing = sub.add_parser('list')
    listing.add_argument('--view', default='MT_ZTITLE')
    listing.add_argument('--parent', default='A')
    search = sub.add_parser('search')
    search.add_argument('keyword')
    search.add_argument('--rows', type=int, default=20)
    meta = sub.add_parser('meta')
    meta.add_argument('--org', required=True)
    meta.add_argument('--table', required=True)
    data = sub.add_parser('data')
    data.add_argument('--org', required=True)
    data.add_argument('--table', required=True)
    data.add_argument('--obj', action='append', default=[], metavar='N=CODE[,CODE]')
    data.add_argument('--where', action='append', default=[], metavar='DIMENSION=NAME')
    data.add_argument('--item', default='ALL')
    data.add_argument('--cycle', default='Y')
    data.add_argument('--latest', type=int, default=3)
    return parser


def main():
    args = build_parser().parse_args()
    context(command=args.cmd)
    key = credential('KOSIS_API_KEY')
    if args.cmd == 'list':
        return {'items': request('statisticsList.do', key, method='getList',
                                 vwCd=args.view, parentListId=args.parent)}
    if args.cmd == 'search':
        result = request('statisticsSearch.do', key, method='getList', searchNm=args.keyword,
                         startCount=0, resultCount=args.rows)
        return {'items': [{'orgId': r.get('ORG_ID'), 'tblId': r.get('TBL_ID'),
                           'name': r.get('TBL_NM'), 'period': {'start': r.get('STRT_PRD_DE'), 'end': r.get('END_PRD_DE')},
                           'start': r.get('STRT_PRD_DE'), 'end': r.get('END_PRD_DE'),
                           'source': r} for r in result]}
    meta = metadata(key, args.org, args.table)
    if args.cmd == 'meta':
        return {'orgId': args.org, 'tblId': args.table, **meta}
    selected = select_dimensions(meta, args.obj, args.where)
    params = {f'objL{n}': codes for n, codes in selected.items()}
    try:
        result = request('Param/statisticsParameterData.do', key, method='getList',
                         orgId=args.org, tblId=args.table, **params, itmId=args.item,
                         prdSe=args.cycle, newEstPrdCnt=args.latest)
    except APIError as exc:
        if exc.details.get('resultCode') == '31':
            counts = {d['number']: len(d['items']) if selected[d['number']] == 'ALL'
                      else len(selected[d['number']].split(',')) for d in meta['dimensions']}
            widest = max(meta['dimensions'], key=lambda d: counts[d['number']], default=None)
            hint = (f" --where {widest['name']}=항목명 또는 --obj {widest['number']}=CODE"
                    if widest else ' --item CODE')
            raise APIError('cell_limit', 'KOSIS 40,000셀 한도 초과. 가장 넓은 분류를 좁히세요:' + hint,
                           resultCode='31', dimensions=meta['dimensions'], selected=params) from None
        raise
    return {'items': result, 'selected': params}


if __name__ == '__main__':
    sys.exit(run('kosis', main))
