"""Compose official-source company research without treating missing data as zero."""
import datetime as dt
import re
from types import SimpleNamespace
import _common
from _common import APIError, context
import law
import kipris
from krdata import data_call, dart_corp, registry_call


def company_name(value):
    return re.sub(r'\s+|주식회사|유한회사|\(주\)|㈜|\(유\)', '', value or '')


def capture(call, fallback):
    context(source=fallback)
    try:
        result = call()
        return {'ok': True, 'source': _common._context.get('source', fallback), 'data': result}
    except APIError as exc:
        return {'ok': False, 'source': _common._context.get('source', fallback),
                'error': {**exc.details, **exc.error()}}
    except (ValueError, OSError) as exc:
        return {'ok': False, 'source': _common._context.get('source', fallback),
                'error': {'code': 'not_found', 'message': str(exc)}}


def unavailable(message):
    raise APIError('identity_unresolved', message)


def dart_company(name, bno):
    if not name: return unavailable('회사명을 확인할 수 없어 DART를 조회하지 못했습니다.')
    code = dart_corp(company_name(name), None)
    result = registry_call('dart', 'company', ['corp_code='+code])
    if bno and result.get('bizr_no', '').replace('-', '') != bno:
        raise APIError('identity_mismatch', 'DART 회사의 사업자등록번호가 입력과 다릅니다.', candidate=result)
    return result


def fraction(text):
    found = re.search(r'(1천|1만|1000|10000|100)분의\s*([\d.]+)', text)
    if not found: raise APIError('rate_unresolved', '법령의 보험료율 표현을 해석하지 못했습니다.')
    denominator = {'1천': 1000, '1만': 10000}.get(found[1]) or int(found[1])
    value = float(found[2]) / denominator
    if not 0 < value < 1: raise APIError('rate_unresolved', '법령 보험료율 범위를 확인하지 못했습니다.')
    return value


def pension_rate(year, today):
    date = today.strftime('%Y%m%d') if year == today.year else f'{year}1231'
    result = law.law(SimpleNamespace(name='국민연금법', id=None, date=date, article='88'))
    article = result['articles'][0]['text']
    paragraph = re.search(r'③(.*?)(?:④|$)', article, re.S)
    if not paragraph: raise APIError('rate_unresolved', '국민연금법 제88조제3항을 찾지 못했습니다.')
    rate = fraction(paragraph[1]) * 2
    root = law.request('lawService.do', 'eflaw', MST=result['master_id'], efYd=result['effective_date'])
    rule = paragraph[1].strip()
    # Read the current act's actual transitional provision; never infer a rate from a reform headline.
    for annex in root.findall('./부칙/*'):
        text = ' '.join(annex.itertext())
        special = re.search(r'제\d+조\(연금보험료에 관한 특례\)(.*?)(?:제\d+조\(|$)', text, re.S)
        if not special: continue
        employee = special[1].split('②', 1)[0]
        match = re.search(rf'{year}년은\s*((?:1천|1만|1000|10000|100)분의\s*[\d.]+)', employee)
        if match:
            rate = fraction(match[1]) * 2
            rule = special[0].strip()
    return {'year': year, 'total_contribution_rate': rate,
            'employee_and_employer_each': rate / 2, 'as_of': date,
            'effective_date': result['effective_date'], 'source': result['link'],
            'article_88': article, 'applied_rule': rule,
            'basis': 'employee contribution plus equal employer contribution'}


def pension_series(name, bno, today, rates, include_estimate=True):
    if not name: return unavailable('정확한 회사명이 없어 NPS 사업장을 선택하지 못했습니다.')
    params = {'wkplNm': company_name(name), 'dataType': 'json'}
    if bno: params['bzowrRgstNo'] = bno[:6]
    base = data_call('NPS_BUSINESS', 'getBassInfoSearchV2', params, 100, 1)
    sources = [_common._context['source']]
    rows = list(base['items']); total = int(base.get('totalCount') or 0); page = 1
    while len(rows) < total and page < 10:
        page += 1
        more = data_call('NPS_BUSINESS', 'getBassInfoSearchV2', params, 100, page)
        sources.append(_common._context['source'])
        if not more['items']: break
        rows.extend(more['items'])
    if len(rows) < total:
        raise APIError('incomplete', 'NPS 검색 결과가 10페이지를 초과합니다. 회사명을 좁히세요.', total=total)
    exact = [r for r in rows if company_name(r.get('wkplNm')) == company_name(name)]
    if not exact:
        raise APIError('selection_required', '회사명과 일치하는 NPS 사업장을 확인하세요.',
                       candidates=sorted({r.get('wkplNm', '') for r in rows}))
    latest = max(str(r['dataCrtYm']) for r in exact)
    year, month = int(latest[:4]), int(latest[4:6]); end = year * 12 + month - 1
    series = []
    for index in range(end-11, end+1):
        y, m = divmod(index, 12); ym = f'{y:04d}{m+1:02d}'
        monthly = [r for r in exact if str(r['dataCrtYm']) == ym]
        item = {'month': ym, 'members': None, 'monthly_billed_won': None,
                'estimated_average_monthly_standard_income_won': None}
        if len(monthly) != 1:
            item.update(ok=False, error={'code': 'selection_required' if monthly else 'no_data',
                                         'message': '해당 월의 NPS 사업장이 여러 개입니다.' if monthly else '해당 월 자료가 없습니다.'},
                        candidates=monthly)
            series.append(item); continue
        row = monthly[0]
        detail = capture(lambda: data_call('NPS_BUSINESS', 'getDetailInfoSearchV2',
                                          {'seq': row['seq'], 'dataType': 'json'}, 1, 1), sources[0])
        sources.append(detail['source']); item.update(seq=row['seq'], source=detail['source'])
        if not detail['ok']:
            item.update(ok=False, error=detail['error']); series.append(item); continue
        details = detail['data']['items']
        if len(details) != 1:
            item.update(ok=False, error={'code': 'no_data', 'message': 'NPS 상세자료가 없습니다.'})
            series.append(item); continue
        raw = details[0]
        members = int(str(raw['jnngpCnt']).replace(',', '')) if str(raw.get('jnngpCnt', '')).replace(',', '').isdigit() else None
        billed = int(str(raw['crrmmNtcAmt']).replace(',', '')) if str(raw.get('crrmmNtcAmt', '')).replace(',', '').isdigit() else None
        item.update(ok=True, members=members, monthly_billed_won=billed, raw=raw)
        if not include_estimate:
            series.append(item)
            continue
        if y not in rates:
            rates[y] = capture(lambda: pension_rate(y, today), law.BASE)
        legal = rates[y]
        if legal['ok']:
            rate = legal['data']['total_contribution_rate']; item['contribution_rate'] = rate
            item['rate_source'] = legal['data']['source']
            if members and billed is not None:
                item['estimated_average_monthly_standard_income_won'] = round(billed / members / rate)
        else:
            item['estimate_error'] = legal['error']
        series.append(item)
    return {'query': params, 'latest_month': latest, 'series': series,
            'complete': all(r['ok'] for r in series), 'sources': sources,
            'identity_basis': 'exact normalized company name, plus masked business-number prefix when supplied',
            'estimate_note': '월 고지금액 / 가입자수 / 해당 연도 보험료율의 추정 기준소득월액입니다. 기준소득월액 상한으로 고소득자의 실제 급여를 과소추정할 수 있습니다. 실제 평균급여나 실수령액이 아닙니다.'}


def patents(name):
    if not name: return unavailable('출원인으로 조회할 회사명이 없습니다.')
    root = kipris.request(kipris.REST, 'applicantNameSearchInfo',
                          {'applicant': company_name(name), 'docsStart': 1, 'docsCount': 5,
                           'patent': 'true', 'utility': 'true', 'sortSpec': 'AD', 'descSort': 'true'}, 'accessKey')
    total = kipris.field(root, 'totalCount', 'totalSearchCount')
    return {'applicant_query': company_name(name), 'total_count': int(total) if total and total.isdigit() else None,
            'latest': [kipris.normalized(node) for node in root.findall('.//PatentUtilityInfo')],
            'scope': 'Provider applicant-name search; patent/utility applications, newest application date first.'}


def financials(company, today):
    if not company.get('ok'): return unavailable('DART 회사 고유번호가 없어 재무제표를 조회하지 못했습니다.')
    year = today.year-(1 if today.month >= 4 else 2)
    data = registry_call('dart', 'fnlttSinglAcnt', ['corp_code='+company['data']['corp_code'],
                         'bsns_year='+str(year), 'reprt_code=11011'])
    rows = data.get('list') or []
    division = 'CFS' if any(r.get('fs_div') == 'CFS' for r in rows) else 'OFS'
    selected = [r for r in rows if r.get('fs_div') == division]
    names = ('자산총계', '부채총계', '자본총계', '매출액', '영업이익', '당기순이익')
    summary = []
    for name in names:
        for row in selected:
            if row.get('account_nm') == name:
                value = row.get('thstrm_amount', '').replace(',', '')
                summary.append({'account': name, 'amount': int(value) if re.fullmatch(r'-?\d+', value) else None,
                                'unit': row.get('currency'), 'raw': row})
                break
    return {'business_year': year, 'report_code': '11011', 'statement': division,
            'summary': summary, 'raw': rows}


def nps(args):
    bno, name = args.bno, args.name
    if bno and not re.fullmatch(r'\d{10}', bno): raise APIError('invalid_params', '--bno는 숫자10자리여야 합니다.')
    identities = []
    if bno:
        names = set()
        for flag in ('1','2'):
            found = capture(lambda flag=flag:data_call('EMPLOYMENT_SANJAE','getGySjBoheomBsshItem',
                            {'v_saeopjaDrno':bno,'opaBoheomFg':flag},100,1),'https://www.data.go.kr/')
            identities.append(found)
            names.update(company_name(r.get('saeopjangNm')) for r in found.get('data',{}).get('items',[])
                         if str(r.get('saeopjaDrno')) == bno and r.get('saeopjangNm'))
        if len(names) != 1:
            raise APIError('selection_required' if names else 'identity_unresolved',
                           '사업자번호와 일치하는 회사명을 유일하게 찾지 못했습니다. --name으로 정확한 회사명을 지정하세요.', candidates=sorted(names), identity_sources=identities)
        name = names.pop()
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
    result = pension_series(name,bno,today,{},include_estimate=False)
    result.pop('estimate_note',None)
    for row in result['series']: row.pop('estimated_average_monthly_standard_income_won',None)
    return {'identity':{'bno':bno,'name':name}, **result,
            'note':'국민연금 최신 공개월부터12개월의 가입자수·월 고지금액입니다. 사업자번호는 고용·산재의 전체번호로 회사명을 확인한 뒤 NPS 앞6자리와 정확한 회사명으로 대조합니다. 미공개·동일월 복수 사업장은0으로 합치지 않습니다.'}


def build(args):
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
    bno, name = args.bno, args.name
    if bno and not re.fullmatch(r'\d{10}', bno):
        raise APIError('invalid_params', '--bno는 숫자 10자리여야 합니다.')
    sections = {}; insurance = {}
    # Full business number resolves a company name before the six-digit NPS match.
    if bno:
        for flag in ('1', '2'):
            insurance[flag] = capture(lambda flag=flag: data_call('EMPLOYMENT_SANJAE', 'getGySjBoheomBsshItem',
                                      {'v_saeopjaDrno': bno, 'opaBoheomFg': flag}, 100, 1), 'https://www.data.go.kr/')
        names = {r.get('saeopjangNm') for s in insurance.values() if s['ok'] for r in s['data']['items']
                 if r.get('saeopjaDrno') == bno}
        normalized = {company_name(n) for n in names if n}
        if len(normalized) == 1: name = next(iter(normalized))
    sections['dart_company'] = capture(lambda: dart_company(name, bno), 'https://opendart.fss.or.kr/api/company.json')
    if sections['dart_company']['ok']:
        company = sections['dart_company']['data']
        bno = bno or company.get('bizr_no', '').replace('-', '') or None
        name = name or company.get('corp_name')
    sections['business_status'] = capture(lambda: data_call('NTS_BUSINESS_STATUS', 'status', {'b_no': bno}, 1, 1)
                                           if bno else unavailable('10자리 사업자등록번호를 확인하지 못했습니다.'), 'https://api.odcloud.kr/api/nts-businessman/v1/status')
    if not insurance and bno:
        for flag in ('1', '2'):
            insurance[flag] = capture(lambda flag=flag: data_call('EMPLOYMENT_SANJAE', 'getGySjBoheomBsshItem',
                                      {'v_saeopjaDrno': bno, 'opaBoheomFg': flag}, 100, 1), 'https://www.data.go.kr/')
    for result in insurance.values():
        if result['ok'] and not result['data'].get('items'):
            result.update(ok=False, error={'code':'no_data','message':'해당 보험의 가입 사업장 자료가 없습니다.'})
    sections['employment_sanjae'] = {'ok': bool(insurance) and all(s['ok'] for s in insurance.values()),
                                    'sources': [s['source'] for s in insurance.values()] or ['https://www.data.go.kr/'], 'data': insurance,
                                    'codes': {'1': '산재', '2': '고용'}}
    if not insurance: sections['employment_sanjae']['error'] = {'code': 'identity_unresolved', 'message': '사업자등록번호가 없습니다.'}
    rates = {}
    rates[today.year] = capture(lambda: pension_rate(today.year, today), law.BASE)
    sections['pension'] = capture(lambda: pension_series(name, bno, today, rates), 'https://www.data.go.kr/')
    if sections['pension']['ok'] and not sections['pension']['data']['complete']:
        sections['pension'].update(ok=False, error={'code':'incomplete_series','message':'일부 월의 사업장 자료를 선택하거나 조회하지 못했습니다.'})
    sections['pension_law'] = {'ok': all(r['ok'] for r in rates.values()),
                               'sources': [r['data']['source'] if r['ok'] else r['source'] for r in rates.values()],
                               'rates_by_year': rates}
    sections['financials'] = capture(lambda: financials(sections['dart_company'], today), 'https://opendart.fss.or.kr/api/fnlttSinglAcnt.json')
    sections['patents'] = capture(lambda: patents(name), kipris.REST)
    context(source='https://www.data.go.kr/', license=None)
    return {'as_of': today.isoformat(), 'identity': {'input_bno': args.bno, 'input_name': args.name, 'bno': bno, 'name': name},
            'sections': sections, 'complete': all(s['ok'] for s in sections.values())}
