#!/usr/bin/env python3
"""Read-only Korean official law lookup through the law.go.kr DRF API."""
import argparse
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from _common import APIError, Parser, credential, context, fetch, run, operation_registry, operation_params, param_pairs
from datetime import datetime
from functools import lru_cache
import html
import json
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET

BASE = 'https://www.law.go.kr/DRF/'
TARGETS = ('law', 'prec', 'expc', 'nlrc', 'ttSpecialDecc', 'moelCgmExpc', 'eiac', 'decc', 'iaciac')
FIELDS = {
    'law': ('법령ID', '법령명한글', '시행일자', '법령상세링크'),
    'prec': ('판례일련번호', '사건명', '선고일자', '판례상세링크'),
    'expc': ('법령해석례일련번호', '안건명', '회신일자', '법령해석례상세링크'),
    'nlrc': ('결정문일련번호', '제목', '등록일', '결정문상세링크'),
    'ttSpecialDecc': ('특별행정심판재결례일련번호', '사건명', '의결일자', '행정심판재결례상세링크'),
    'moelCgmExpc': ('법령해석일련번호', '안건명', '해석일자', '법령해석상세링크'),
    'eiac': ('결정문일련번호', '사건명', '의결일자', '결정문상세링크'),
    'decc': ('행정심판재결례일련번호', '사건명', '의결일자', '행정심판례상세링크'),
    'iaciac': ('결정문일련번호', '사건', '의결일자', '결정문상세링크'),
}


@lru_cache(maxsize=1)
def target_registry():
    try:
        endpoints = operation_registry('law')['endpoints']
    except APIError as exc:
        if exc.code != 'registry_missing': raise
        return {}
    result = {}
    for endpoint in endpoints:
        target = endpoint['target']
        record = result.setdefault(target, {'id': target, 'name_ko': endpoint['title_ko'], 'operations': []})
        record['operations'].append(endpoint)
    return result


def caller_params(args):
    """--param values, {} beside an own --id or --query, else None: only then the guide's sample record is asked for."""
    if args.param:
        return param_pairs(args.param)
    return {} if getattr(args, 'id', None) or getattr(args, 'query', None) else None


def registry_lookup(args):
    record = target_registry()[args.target]
    kind = 'list' if args.command == 'search' else 'body'
    operation = next((e for e in record['operations'] if e['kind'] == kind and
                      (not args.operation or e['id'] == args.operation)), None)
    if operation is None:
        raise APIError('not_found', '등록된 대상/가이드를 확인하세요.', guides=[e['id'] for e in record['operations']])
    automatic = {'OC': True, **operation.get('fixed_query', {}), 'target': args.target}
    supplied = caller_params(args)
    if args.command == 'search' and args.query:
        automatic['query'] = args.query
    if args.command == 'case' and args.id: automatic['ID'] = args.id
    params = operation_params(operation, supplied, automatic)
    params.update({k:v for k,v in automatic.items() if k != 'OC'})
    if args.command == 'search': params['display'] = args.display
    params['OC'] = credential('LAW_GO_KR_OC', 'test', 'test-sample')
    raw = fetch(operation['url'], params=params)
    body = raw.decode('utf-8', errors='replace')
    if not body.strip():
        raise APIError('not_found', '법령 API가 빈 본문을 반환했습니다.', resultCode='empty_body')
    fmt = str(params.get('type', 'XML')).upper()
    if fmt == 'HTML':
        return {'target': args.target, 'guide': operation['id'], 'format': 'html', 'html': body}
    if fmt == 'JSON':
        return {'target': args.target, 'guide': operation['id'], 'format': 'json', 'response': json.loads(body)}
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise APIError('http_error', '법령 XML 응답을 확인하세요.') from None
    code = root.findtext('resultCode')
    if code and code not in ('00', '0'):
        raise APIError('http_error', root.findtext('resultMsg') or code, resultCode=code)
    if root.tag == 'Response' and '검증에 실패' in (root.findtext('result') or ''):
        raise APIError('auth_error', '법령 API OC/IP 검증에 실패했습니다.')
    total = root.findtext('totalCnt')
    if total == '0':
        raise APIError('not_found', '법령 API 조회 결과가 없습니다.', resultCode='no_data')
    content = data(root) if len(root) else clean(root.text)
    if not content or (not len(root) and re.search(r'없습니다|no\s+(?:data|results)', str(content), re.I)):
        raise APIError('not_found', str(content) or '법령 API 본문에 자료가 없습니다.', resultCode='no_data')
    return {'target': args.target, 'guide': operation['id'], 'format': 'xml',
            'total_count': int(total) if total else None, 'response': content}


def target_fields(target):
    record = target_registry().get(target, {})
    fields = record.get('fields')
    if fields:
        return tuple(fields.get(k, '') for k in ('id', 'title', 'date', 'link'))
    return FIELDS['law' if target == 'eflaw' else target]


def target_operation(args, name, automatic):
    record = target_registry().get(args.target, {})
    operation = next((o for o in record.get('operations', []) if o.get('kind') == ('list' if name == 'search' else 'body')), {})
    supplied = caller_params(args)
    params = operation_params(operation, supplied, {'OC': True, 'target': args.target, 'type': 'XML', **automatic})
    params.update(automatic)
    for key in ('OC', 'target', 'type'):
        params.pop(key, None)
    return params


class LookupError(APIError):
    def __init__(self, status, message, **details):
        code = 'not_found' if status in ('not_found', 'article_not_found', 'ambiguous_law') else 'http_error'
        super().__init__(code, '요청한 법령·조문 또는 API 응답을 확인하세요.', status=status, **details)


def clean(value):
    # Keep legal angle-bracket amendment annotations; strip only known HTML tags.
    value = re.sub(r'<br\s*/?>|</(?:p|div|li|tr)>', '\n', value or '', flags=re.I)
    value = re.sub(r'</?(?:p|div|span|b|strong|i|em|a|table|tbody|tr|td|ul|ol|li)\b[^>]*>', '', value, flags=re.I)
    return html.unescape(value).strip()


def text(node, name):
    return clean(node.findtext(name, default=''))


def data(node):
    result = {}
    for child in node:
        value = data(child) if len(child) else clean(child.text)
        if child.tag in result:
            if not isinstance(result[child.tag], list):
                result[child.tag] = [result[child.tag]]
            result[child.tag].append(value)
        else:
            result[child.tag] = value
    return result


def request(endpoint, target, **params):
    url = BASE + endpoint + '?' + urllib.parse.urlencode({
        'OC': credential('LAW_GO_KR_OC', 'test', 'test-sample'), 'target': target,
        'type': 'XML', **params})
    body = fetch(url)
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        raise LookupError('invalid_response', 'Official API did not return XML; check OC/service approval') from None
    if root.tag == 'Response' and '검증에 실패' in (root.findtext('result') or ''):
        # law.go.kr checks the OC against the caller's registered public IP (2026-10-28: an unregistered host got this).
        raise APIError('auth_error', 'OC가 없거나 이 기기의 공인 IP가 등록되지 않았습니다. '
                       'open.law.go.kr OPEN API 신청의 수정에서 IP를 추가하세요.',
                       action='https://open.law.go.kr/')
    code = root.findtext('resultCode')
    if code and code != '00':
        raise LookupError('api_error', text(root, 'resultMsg') or 'Official API rejected request', code=code)
    if root.tag.lower() in ('error', 'html') or root.find('.//error') is not None:
        raise LookupError('api_error', 'Official API returned an error; check OC/service approval')
    if endpoint == 'lawSearch.do' and root.find('totalCnt') is None:
        raise LookupError('invalid_response', 'Official API returned no search metadata; check OC/service approval')
    return root


def citation_link(target, identifier, effective=None):
    if target in ('law', 'eflaw'):
        params = {'lsiSeq': identifier, 'efYd': effective}
        return 'https://www.law.go.kr/LSW/lsInfoP.do?' + urllib.parse.urlencode({k: v for k, v in params.items() if v})
    # The official detail service accepts the public sample; never expose an issued OC.
    return BASE + 'lawService.do?' + urllib.parse.urlencode({
        'OC': 'test', 'target': target, 'ID': identifier, 'type': 'HTML'})


def rows(root, target):
    tag = target_registry().get(target, {}).get('list_tag') or {'law': 'law', 'eflaw': 'law', 'ttSpecialDecc': 'decc', 'moelCgmExpc': 'cgmExpc'}.get(target, target)
    return root.findall(tag)


def normalize(node, target):
    names = target_fields(target)
    identifier, title, date, _ = (text(node, key) for key in names)
    master = text(node, '법령일련번호')
    return {'id': identifier, 'title': title, 'date': date,
            'link': citation_link(target, master or identifier, date), **(
                {'master_id': master, 'promulgation_date': text(node, '공포일자'),
                 'amendment': text(node, '제개정구분명'), 'state': text(node, '현행연혁코드')}
                if target in ('law', 'eflaw') else {})}


DEFAULT_SEARCH_TARGETS = ('law', 'prec', 'expc', 'nlrc', 'moelCgmExpc')


def _search_target(args, target, query):
    scoped = argparse.Namespace(**vars(args))
    scoped.target = target
    scoped.query = query
    automatic = {'display': args.display}
    if query is not None:
        automatic['query'] = query
    params = target_operation(scoped, 'search', automatic)
    root = request('lawSearch.do', target, **params)
    return {'target': target, 'query': query,
            'total_count': int(text(root, 'totalCnt') or 0),
            'results': [normalize(node, target) for node in rows(root, target)]}


def add_detail(result, target, identifier):
    """Add the body of one hit. Some lists name decisions whose body the API does not have; the hits still count."""
    try:
        result['detail'] = case(argparse.Namespace(target=target, id=identifier, param=[], operation=None))
    except APIError as exc:
        link = next((row['link'] for row in result['results'] if row['id'] == identifier), 'https://www.law.go.kr/')
        result.update(status='partial', detail_error={
            'target': target, 'id': identifier, 'code': exc.code, 'message': exc.message, 'link': link})


def search(args):
    query = getattr(args, 'query', None)
    if args.target:
        result = _search_target(args, args.target, query)
        if args.detail and result['results']:
            add_detail(result, args.target, args.id or result['results'][0]['id'])
        return result
    targets = list(DEFAULT_SEARCH_TARGETS)
    per, combined, errors = [], [], []
    for target in targets:
        try:
            one = _search_target(args, target, query)
        except APIError as exc:
            errors.append({'target': target, 'code': exc.code, 'message': exc.message})
            continue
        per.append({'target': target, 'total_count': one['total_count'], 'returned': len(one['results'])})
        combined.extend({**row, 'target': target} for row in one['results'])
    if not per and errors:
        first = errors[0]
        raise APIError(first['code'], first['message'], target_errors=errors)
    result = {'target': ','.join(targets), 'targets': targets, 'query': query,
              'total_count': sum(item['total_count'] for item in per),
              'results': combined, 'by_target': per}
    if errors:
        result.update(status='partial', target_errors=errors)
    if args.detail and combined:
        chosen = next((row for row in combined if args.id and row['id'] == args.id), combined[0])
        add_detail(result, chosen['target'], args.id or chosen['id'])
    return result


def law_id(args):
    if args.id:
        return args.id
    root = request('lawSearch.do', 'eflaw', query=args.name, nw=3, display=100)
    found = [(text(node, '법령ID'), {text(node, '법령명한글'), text(node, '법령약칭명')}) for node in rows(root, 'eflaw')]
    matches = {identifier for identifier, names in found if args.name in names}
    if not matches:   # 조세특례제한법시행령 is 조세특례제한법 시행령
        joined = lambda name: re.sub(r'\s+', '', name)
        matches = {identifier for identifier, names in found if joined(args.name) in map(joined, names)}
    if len(matches) != 1:
        raise LookupError('ambiguous_law' if matches else 'not_found',
                          'Use an exact official law name or --id',
                          candidates=[normalize(node, 'eflaw') for node in rows(root, 'eflaw')])
    return matches.pop()


def versions(identifier, cutoff=None):
    # lsHistory is HTML-only. The documented eflaw list supplies structured
    # amendment history, including separately effective parts of one master.
    params = {'LID': identifier, 'sort': 'efdes', 'display': 1 if cutoff else 100}
    if cutoff:
        params['efYd'] = '00010101~' + cutoff
    page = 1
    while True:
        root = request('lawSearch.do', 'eflaw', page=page, **params)
        found = rows(root, 'eflaw')
        yield from found
        if cutoff or page * 100 >= int(text(root, 'totalCnt') or 0) or not found:
            break
        page += 1


def article_text(node):
    return '\n'.join(clean(part.text) for part in node.iter()
                     if part.tag in ('조문내용', '항내용', '호내용', '목내용', '조문참고자료')
                     and clean(part.text))


def law(args):
    identifier = law_id(args)
    chosen = next(versions(identifier, args.date), None)
    if chosen is None:
        raise LookupError('not_found', 'No effective version on or before requested date')
    master, effective = text(chosen, '법령일련번호'), text(chosen, '시행일자')
    params = {'MST': master, 'efYd': effective}
    if args.article:
        number, _, branch = args.article.partition('의')
        params['JO'] = f'{int(number):04d}{int(branch or 0):02d}'
    root = request('lawService.do', 'eflaw', **params)
    basic = root.find('기본정보')
    if basic is None or not text(basic, '법령ID'):
        raise LookupError('invalid_response', 'Official API returned no statute body')
    articles = []
    for node in root.findall('./조문/조문단위'):
        if text(node, '조문여부') != '조문':
            continue
        number = text(node, '조문번호')
        branch = text(node, '조문가지번호')
        label = number + ('의' + branch if branch and int(branch) else '')
        if args.article and label != args.article:
            continue
        articles.append({'article': label, 'title': text(node, '조문제목'),
                         'text': article_text(node), 'content': data(node)})
    if args.article and not articles:
        raise LookupError('article_not_found', 'Requested article is absent in the selected version',
                          effective_date=effective)
    return {'target': 'eflaw', 'title': text(basic, '법령명_한글'),
            'id': text(basic, '법령ID'), 'master_id': master,
            'as_of': args.date, 'effective_date': text(basic, '시행일자'),
            'promulgation_date': text(basic, '공포일자'),
            'link': citation_link('eflaw', master, effective), 'articles': articles}


def history(args):
    identifier = law_id(args)
    return {'id': identifier, 'results': [normalize(node, 'eflaw') for node in versions(identifier)]}


def case(args):
    if args.target == 'law' and args.id:  # a statute has articles, not a decision body
        return law(argparse.Namespace(id=args.id, name=None, date=datetime.now().strftime('%Y%m%d'), article=None))
    params = target_operation(args, 'case', {'ID': args.id} if args.id else {})
    identifier = params.get('ID') or params.get('MST')
    if not identifier:
        raise APIError('missing_params', '필수 파라미터 누락: ID (--id)', missing_params=['ID'])
    args.id = str(identifier)
    root = request('lawService.do', args.target, **params)
    fields = data(root)
    body_fields = target_registry().get(args.target, {}).get('body_fields', {})
    title = next((text(root, key) for key in (body_fields.get('title', ''), target_fields(args.target)[1], '사건명', '안건명', '제목') if key and text(root, key)), '')
    if not title:
        raise LookupError('not_found', 'Official API returned no decision/interpretation body')
    number = next((text(root, key) for key in ('사건번호', '안건번호', '청구번호') if text(root, key)), '')
    if not number:
        # Some tax detail records omit 청구번호 although the official list has it.
        listing = request('lawSearch.do', args.target, query=title.split()[0], display=100)
        id_field = target_fields(args.target)[0]
        match = next((node for node in rows(listing, args.target) if text(node, id_field) == args.id), None)
        if match is not None:
            number = next((text(match, key) for key in ('사건번호', '안건번호', '청구번호') if text(match, key)), '')
    return {'target': args.target, 'id': args.id, 'title': title,
            'case_number': number or None,
            'date': next((text(root, key) for key in ('선고일자', '해석일자', '의결일자', '등록일') if text(root, key)), ''),
            'link': citation_link(args.target, args.id),
            'question': text(root, '질의요지') or None, 'answer': text(root, '회답') or None, 'content': fields}


def valid_date(value):
    try:
        if not re.fullmatch(r'\d{8}', value):
            raise ValueError
        datetime.strptime(value, '%Y%m%d')
    except ValueError:
        raise argparse.ArgumentTypeError('date must be a valid YYYYMMDD') from None
    return value


def article(value):
    value = re.sub(r'\s+', '', value)
    # Whole article, optionally followed by its 항/호/목 (read the whole article):
    # 제18조의2 제3항, 18조의2, 제18조의2제3항, 17-3, 18의2, 18.
    match = re.fullmatch(
        r'(?:제)?([1-9]\d{0,3})(?:조)?(?:의([1-9]\d?)|-([1-9]\d?))?'
        r'(?:제?[1-9]\d{0,3}항)?(?:제?[1-9]\d{0,3}호)?(?:[가-힣]목)?', value)
    if match:
        branch = match[2] or match[3]
        return match[1] + ('의' + branch if branch else '')
    prefix = re.match(r'(?:제)?([1-9]\d{0,3})(?:조)?(?:의([1-9]\d?)|-([1-9]\d?))?', value)
    if prefix and re.search(r'[항호목]', value[prefix.end():]):
        branch = prefix[2] or prefix[3]
        normalized = prefix[1] + ('의' + branch if branch else '')
        raise APIError('unsupported_subarticle', '항·호·목 단독 선택은 지원하지 않습니다. 조 전체의 본문과 content에서 해당 항·호·목을 확인하세요.',
                       action=f'같은 law 명령에서 --article {normalized} 사용',
                       supported_scope='whole_article', normalized_article=normalized)
    raise APIError('invalid_params', '조문은 제18조의2, 18조의2, 18의2, 제18조의2 제3항 또는 18 형식으로 지정하세요.',
                   action='law.py law --help', supported_scope='whole_article')


def decision(row):
    return ' · '.join(filter(None, [f"[{row['title']}]({row['link']})", row.get('case_number'), row.get('date') or row.get('effective_date')]))


def markdown(result):
    lines = [f"Credential: {result['credential']}"]
    if not result['ok']:
        return '\n'.join(lines + [f"{result['error']['code']}: {result['error']['message']} · {result['error']['action']}"])
    if 'articles' in result:
        for row in result['articles']:
            number, _, branch = row['article'].partition('의')
            label = f'제{number}조' + ('의' + branch if branch else '')
            lines += [f"[{result['title']} {label}]({result['link']}) · 시행 {result['effective_date']} · 기준 {result['as_of']}", row['text']]
    elif 'results' in result:
        if result.get('targets'):
            lines += [f"Targets: {', '.join(result['targets'])}"]
            lines += [f"Not searched: {row['target']} ({row['message']})" for row in result.get('target_errors', [])]
            lines += [f"- [{row.get('target', '')}] [{row['title']}]({row['link']}) · {row['date']} · ID {row['id']}" for row in result['results']]
        else:
            lines += [f"- [{row['title']}]({row['link']}) · {row['date']} · ID {row['id']}" for row in result['results']]
        if not result['results']:
            lines += ['No results.']
        if result.get('detail'):
            lines += ['Detail: ' + decision(result['detail'])]
        if result.get('detail_error'):
            row = result['detail_error']
            lines += [f"Detail not available: [{row['target']} {row['id']}]({row['link']}) ({row['message']})"]
    elif 'title' in result:
        lines += [decision(result)]
    else:  # a target known only from its API guide has no common fields to cite
        return json.dumps(result, ensure_ascii=False, indent=2)
    return '\n\n'.join(lines)


def build_parser():
    parser = Parser(description=__doc__)
    parser.add_argument('--md', action='store_true', help='short Markdown citation block')
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ('search', 'law', 'history', 'case'):
        child = sub.add_parser(command)
        child.add_argument('--md', action='store_true', default=argparse.SUPPRESS, help='short Markdown citation block')
        if command in ('law', 'history'):
            group = child.add_mutually_exclusive_group(required=True)
            group.add_argument('--name')
            group.add_argument('--id')
        if command == 'law':
            child.add_argument('--date', type=valid_date, default=datetime.now().strftime('%Y%m%d'))
            child.add_argument('--article', type=article)
        if command in ('search', 'case'):
            child.add_argument('--target', required=(command == 'case'))
            child.add_argument('--param', action='append', default=[])
            child.add_argument('--operation', help='exact registry guide ID for an alternate format or service')
        if command == 'search':
            child.add_argument('word', nargs='*', help='검색어 (same as --query; --target omitted searches the usual targets)')
            child.add_argument('--query')
            child.add_argument('--detail', action='store_true', help='fetch chosen --id or top result body')
            child.add_argument('--id', help='result ID for --detail')
            child.add_argument('--display', type=int, choices=range(1, 101), default=20, metavar='1..100')
        if command == 'case':
            child.add_argument('--id')
    return parser


def main():
    args = build_parser().parse_args()
    context(command=args.command, source=BASE)
    if args.command == 'search':
        if not args.query and getattr(args, 'word', None):
            args.query = ' '.join(args.word).strip()
        if not args.target and args.operation:
            raise APIError('missing_params', '--operation을 쓰려면 --target을 지정하세요.', missing_params=['target'])
    if args.command in ('search', 'case') and args.target:
        registry = target_registry()
        args.target = next((t['id'] for t in registry.values() if args.target == t.get('name_ko')), args.target)
        if args.target not in registry and args.target not in (*TARGETS, 'eflaw'):
            raise APIError('not_found', '등록되지 않은 법령 대상: ' + args.target,
                           targets=[{'id': k, 'name_ko': v.get('name_ko')} for k, v in registry.items()])
    credential('LAW_GO_KR_OC', 'test', 'test-sample')
    if args.command in ('search','case') and args.target and (args.operation or args.target not in FIELDS):
        return registry_lookup(args)
    return {'status': 'success', **globals()[args.command](args)}


if __name__ == '__main__':
    sys.exit(run('law', main, markdown))
