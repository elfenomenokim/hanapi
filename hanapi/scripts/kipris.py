#!/usr/bin/env python3
"""Read KIPRIS Plus Korean patent/utility publications and bibliography."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import re
import sys
import xml.etree.ElementTree as ET
from _common import APIError, Parser, credential, context, fetch, run, operation_registry, operation_params, param_pairs

SPEC = 'https://plus.kipris.or.kr/portal/main/contents.do?menuNo=210165'
KIPO = 'http://plus.kipris.or.kr/kipo-api/kipi/patUtiModInfoSearchSevice/'
REST = 'http://plus.kipris.or.kr/openapi/rest/patUtiModInfoSearchSevice/'


def request(base, operation, params, key_name='ServiceKey'):
    params = {**params, key_name: credential('KIPRIS_API_KEY')}
    # Shared fetch uses urlencode, preserving embedded '='/'+'/'/' in the key.
    try:
        root = ET.fromstring(fetch(base+operation, params=params))
    except ET.ParseError:
        raise APIError('http_error', 'KIPRIS XML 응답을 확인하세요.', SPEC) from None
    code = root.findtext('.//resultCode')
    message = root.findtext('.//resultMsg', '')
    populated = root.find('.//body')
    populated = populated is not None and any((node.text or '').strip() for node in populated.iter())
    # Several ordered products leave both header fields empty on valid bodies.
    if not code and populated and not message:
        return root
    if code is None:
        raise APIError('http_error', 'KIPRIS 결과 코드가 없습니다.', SPEC)
    if code not in ('00', '0'):
        upper = message.upper()
        kind = 'auth_error' if any(word in upper for word in ('KEY', 'AUTH', 'DENIED', 'ACCESS')) else 'not_found' if any(word in upper for word in ('NODATA', 'NO_DATA')) else 'http_error'
        raise APIError(kind, f'KIPRIS resultCode={code}, resultMsg={message}', SPEC,
                       resultCode=code, provider_message=message)
    return root


def field(node, *names):
    names = {name.lower() for name in names}
    values = []
    for element in node.iter():
        if element.tag.lower() in names and element.text and element.text.strip():
            value = element.text.strip()
            if value not in values: values.append(value)
    return '|'.join(values) or None


def compact(value, length):
    if not value: return None
    digits = re.sub(r'[\s.\-/]', '', value)
    return digits if digits.isdigit() and len(digits) == length else value


def normalized(node):
    summary = node.find('.//biblioSummaryInfo')
    identity = summary if summary is not None else node
    abstract = field(node, 'abstract', 'astrtCont') or ''
    applicant = field(node, 'applicant', 'applicantName')
    if not applicant:
        applicant = '|'.join(n.text.strip() for n in node.findall('.//applicantInfo/name') if n.text) or None
    return {'applicant': applicant,
            'applicationNumber': compact(field(identity, 'applicationNumber'), 13),
            'applicationDate': compact(field(identity, 'applicationDate'), 8),
            'inventionTitle': field(identity, 'inventionTitle', 'inventionName'),
            'registerStatus': field(identity, 'registerStatus', 'RegistrationStatus'),
            'IPC': field(node, 'ipcNumber', 'InternationalpatentclassificationNumber'),
            'openDate': compact(field(identity, 'openDate', 'OpeningDate'), 8),
            'registerDate': compact(field(identity, 'registerDate', 'RegistrationDate'), 8),
            'publicationDate': compact(field(identity, 'publicationDate', 'PublicDate'), 8),
            'abstract': abstract[:600], 'abstractTruncated': len(abstract) > 600}


def tree(node):
    if not len(node): return (node.text or '').strip()
    result = {}
    for child in node:
        value = tree(child)
        if child.tag in result:
            if not isinstance(result[child.tag], list): result[child.tag] = [result[child.tag]]
            result[child.tag].append(value)
        else: result[child.tag] = value
    return result


def build_parser():
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for command, argument in [('search', 'word'), ('applicant', 'name')]:
        child = sub.add_parser(command)
        child.add_argument(argument)
        child.add_argument('--rows', type=int, default=10)
        child.add_argument('--page', type=int, default=1)
    sub.add_parser('detail').add_argument('application_number')
    generic = sub.add_parser('call')
    generic.add_argument('product'); generic.add_argument('operation')
    generic.add_argument('--param', action='append', default=[])
    return parser


def main():
    args = build_parser().parse_args()
    context(command=args.command, license='KIPRIS Plus product terms and your subscription period apply.')
    if args.command == 'call':
        registry = operation_registry('kipris')
        candidates = [e for e in registry['endpoints'] if args.product in
                      (e['id'].split('/')[0], e.get('service'), e.get('service_code'))]
        operation = next((e for e in candidates if e['operation'] == args.operation), None)
        if operation is None:
            raise APIError('not_found', '등록되지 않은 상품/작업: ' + args.product + '/' + args.operation,
                           products=sorted({e['id'].split('/')[0] for e in registry['endpoints']}),
                           operations=[e['operation'] for e in candidates])
        key_name = operation['auth_param']
        params = operation_params(operation, param_pairs(args.param) if args.param else None, {key_name: True})
        base, name = operation['url'].rsplit('/', 1)
        root = request(base+'/', name, params, key_name)
        return {'product': args.product, 'operation': args.operation,
                'resultCode': root.findtext('.//resultCode') or None, 'response': tree(root)}
    if args.command == 'detail':
        number = re.sub(r'[\s-]', '', args.application_number)
        if not re.fullmatch(r'\d{13}', number): raise ValueError('application number')
        root = request(KIPO, 'getBibliographyDetailInfoSearch', {'applicationNumber': number})
        body = root.find('.//body')
        if body is None or not field(body, 'applicationNumber'):
            raise APIError('not_found', '해당 출원번호의 서지정보가 없습니다.', SPEC)
        return {'resultCode': '00', 'item': normalized(body), 'bibliography': tree(body)}
    if not 1 <= args.rows <= 500 or args.page < 1: raise ValueError('paging')
    if args.command == 'search':
        root = request(KIPO, 'getWordSearch', {'word': args.word, 'year': 0,
                       'numOfRows': args.rows, 'pageNo': args.page})
        nodes = root.findall('.//body/items/item')
    else:
        root = request(REST, 'applicantNameSearchInfo', {'applicant': args.name,
                       'docsStart': args.page, 'docsCount': args.rows,
                       'patent': 'true', 'utility': 'true', 'sortSpec': 'AD', 'descSort': 'true'}, 'accessKey')
        nodes = root.findall('.//PatentUtilityInfo')
    total = field(root, 'totalCount', 'totalSearchCount')
    items = [normalized(node) for node in nodes]
    if not items and total and total != '0':
        raise APIError('http_error', 'KIPRIS 목록 응답 구조를 확인하세요.', SPEC)
    return {'resultCode': '00', 'page': args.page, 'rows': args.rows,
            'totalCount': int(total) if total and total.isdigit() else None, 'items': items}


if __name__ == '__main__':
    sys.exit(run('kipris', main))
