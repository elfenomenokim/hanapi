#!/usr/bin/env python3
"""Search the official CISA known exploited vulnerabilities catalog."""
import datetime as dt
import sys
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from _common import Parser, context, fetch_json, read_cache, write_cache, run

URL = 'https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json'


def build_parser():
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest='cmd', required=True)
    search = sub.add_parser('search')
    for name in ('cve', 'vendor', 'product', 'since'):
        search.add_argument('--'+name)
    return parser


def main():
    args = build_parser().parse_args()
    context(command=args.cmd, source=URL)
    if args.since:
        dt.date.fromisoformat(args.since)
    data = read_cache('kev.json', 86400)
    origin = 'cache' if data is not None else 'live'
    if data is None:
        data = fetch_json(URL)
        write_cache('kev.json', data)
    rows = data['vulnerabilities']
    matches = [row for row in rows
               if (not args.cve or row.get('cveID', '').lower() == args.cve.lower())
               and (not args.vendor or args.vendor.lower() in row.get('vendorProject', '').lower())
               and (not args.product or args.product.lower() in row.get('product', '').lower())
               and (not args.since or row.get('dateAdded', '') >= args.since)]
    return {'retrieval': origin, 'catalogVersion': data.get('catalogVersion'),
            'dateReleased': data.get('dateReleased'), 'total': len(rows),
            'matched': len(matches), 'items': matches}


if __name__ == '__main__':
    sys.exit(run('kev', main))
