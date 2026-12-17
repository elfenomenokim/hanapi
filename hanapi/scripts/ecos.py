#!/usr/bin/env python3
"""Live Bank of Korea ECOS statistics."""
import sys
import urllib.parse
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from _common import APIError, Parser, credential, context, fetch_json, run


def build_parser():
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest='cmd', required=True)
    for name in ('tables', 'items', 'search', 'key-stats', 'meta', 'word'):
        child = sub.add_parser(name)
        child.add_argument('--start', type=int, default=1)
        child.add_argument('--end', type=int, default=10)
        if name in ('items', 'search'):
            child.add_argument('stat_code')
        if name in ('meta', 'word'):
            child.add_argument('name', help='데이터명(meta) 또는 용어(word)')
        if name == 'key-stats': child.add_argument('--name', help='search all key-stat names before filtering')
        if name == 'search':
            child.add_argument('--cycle', required=True)
            child.add_argument('--from', dest='begin', required=True)
            child.add_argument('--to', required=True)
            child.add_argument('--item', action='append', default=[])
    return parser


def main():
    args = build_parser().parse_args()
    context(command=args.cmd)
    key = credential('ECOS_API_KEY', 'sample')
    paths = {'tables': 'StatisticTableList', 'items': 'StatisticItemList',
             'search': 'StatisticSearch', 'key-stats': 'KeyStatisticList',
             'meta': 'StatisticMeta', 'word': 'StatisticWord'}
    parts = [paths[args.cmd], key, 'json', 'kr', str(args.start), str(args.end)]
    if args.cmd in ('items', 'search'):
        parts.append(args.stat_code)
    if args.cmd in ('meta', 'word'):
        parts.append(args.name)
    if args.cmd == 'search':
        parts.extend([args.cycle, args.begin, args.to, *args.item])
    if args.start < 1 or args.end < args.start or (args.cmd == 'search' and len(args.item) > 4):
        raise ValueError('range')
    if args.cmd == 'key-stats' and args.name:
        parts[4:6] = ['1','10' if key == 'sample' else '1000']
    url = 'https://ecos.bok.or.kr/api/' + '/'.join(urllib.parse.quote(p, safe='') for p in parts) + '/'
    result = fetch_json(url)
    if 'RESULT' in result:
        code = result['RESULT'].get('CODE', '')
        raise APIError('auth_error' if code == 'INFO-100' else 'not_found' if code == 'INFO-200' else 'http_error',
                       'ECOS 응답 코드를 확인하세요.', resultCode=code)
    output = {'data': result}
    if args.cmd == 'key-stats' and args.name:
        body = result.get('KeyStatisticList', {})
        rows = list(body.get('row', [])); total = int(body.get('list_total_count', len(rows)))
        width = 10 if key == 'sample' else 1000
        while len(rows) < total:
            parts[4:6] = [str(len(rows)+1),str(min(len(rows)+width,total))]
            more_url = 'https://ecos.bok.or.kr/api/' + '/'.join(urllib.parse.quote(p, safe='') for p in parts) + '/'
            more = fetch_json(more_url).get('KeyStatisticList', {}).get('row', [])
            if not more: break
            rows.extend(more)
        matches = [r for r in rows if args.name.replace(' ','') in str(r.get('KEYSTAT_NAME') or '').replace(' ','')]
        body['row'] = matches
        output.update(query=args.name, matched=len(matches), scanned=len(rows), search_complete=len(rows)>=total)
    if args.cmd == 'search':
        body = result.get('StatisticSearch', {})
        latest = max((str(r.get('TIME','')) for r in body.get('row', [])), default=None)
        complete = args.end >= int(body.get('list_total_count', 0))
        if not complete:
            # The observation page may end before the newest month. Obtain its
            # publication boundary from the provider's item metadata instead.
            meta_url = 'https://ecos.bok.or.kr/api/' + '/'.join(urllib.parse.quote(p, safe='') for p in
                       ['StatisticItemList', key, 'json', 'kr', '1', '1000', args.stat_code]) + '/'
            metadata = fetch_json(meta_url).get('StatisticItemList', {})
            item_rows = [r for r in metadata.get('row', []) if r.get('CYCLE') == args.cycle
                         and (not args.item or str(r.get('ITEM_CODE')) in args.item)]
            latest = max((str(r.get('END_TIME','')) for r in item_rows), default=None)
        output['latest_available_period'] = latest
        if latest and latest < args.to:
            output['note'] = f"최근 공개된 기간은 {latest}입니다. 요청 종료기간 {args.to} 자료는 아직 공개되지 않았습니다."
    return output


if __name__ == '__main__':
    sys.exit(run('ecos', main))
