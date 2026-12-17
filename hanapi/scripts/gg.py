"""Gyeonggi Data Dream public APIs using the provider's shared key."""
import datetime as dt
import re
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common
from _common import APIError, credential, context, fetch_json

BASE = 'https://openapi.gg.go.kr/'
PORTAL = 'https://data.gg.go.kr/'
BROWSER_UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36'
KST = dt.timezone(dt.timedelta(hours=9))


def page(service, params=None, rows=100, index=1):
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', service): raise APIError('invalid_params', 'GG 서비스 코드를 확인하세요.')
    if rows < 1 or index < 1: raise APIError('invalid_params', '페이지 크기는 양수여야 합니다.')
    params = params or {}
    if any(k.lower() in ('key', 'type', 'pindex', 'psize') for k in params):
        raise APIError('invalid_params', 'KEY/Type/pIndex/pSize는 키 환경변수와 --rows로 처리합니다.')
    context(source=PORTAL, action=PORTAL, license=None)
    key = credential('GG_OPENAPI_KEY')
    payload = fetch_json(BASE+service, params={'KEY':key,'Type':'json','pIndex':index,'pSize':rows,**params}, headers={'User-Agent':BROWSER_UA})
    blocks = payload.get(service) or []
    head = {}
    for block in blocks:
        for item in block.get('head', []): head.update(item)
    result = head.get('RESULT') or payload.get('RESULT') or {}
    code = str(result.get('CODE') or '')
    if code not in ('INFO-000', 'INFO-200'):
        raise APIError('auth_error' if code in ('ERROR-290','ERROR-300','ERROR-301','ERROR-310') else 'http_error',
                       '경기데이터드림 '+code+': '+str(result.get('MESSAGE') or ''), resultCode=code)
    items = [row for block in blocks for row in block.get('row', [])]
    return {'service':service,'items':items,'totalCount':int(head.get('list_total_count') or len(items)),
            'returned':len(items),'resultCode':code,'source':_common._context.get('source'),'attribution':'경기도 경기데이터드림',
            'license':None,'page':index,'page_size':rows}


def call(service, params=None, rows=1000):
    result = page(service, params, rows)
    items = list(result['items']); total = result['totalCount']; index = 1
    while len(items) < total:
        index += 1
        more = page(service, params, rows, index)
        if not more['items']: break
        items.extend(more['items'])
    if len(items) < total:
        raise APIError('http_error','경기데이터드림 전체 페이지를 받지 못했습니다.',scanned=len(items),totalCount=total,pages=index)
    return {**result,'items':items,'returned':len(items),'scanned':len(items),'pages':index,'search_complete':True}


def city_name(value):
    if not value or value.endswith(('시','군','구')): return value
    return value+('군' if value in ('가평','양평','연천') else '시')


def date_text(value):
    return re.sub(r'\D','',str(value or ''))[:8]


def events(args):
    begin = args.begin or dt.datetime.now(KST).date().isoformat()
    dt.date.fromisoformat(begin)
    if args.end: dt.date.fromisoformat(args.end)
    if args.end and args.end < begin: raise APIError('invalid_params','--from은 --to보다 늦을 수 없습니다.')
    result = call('GGCULTUREVENTSTUS')
    city = city_name(args.city); token = (city or '').removesuffix('시').removesuffix('군')
    matches = []; dates_unknown = 0
    for row in result['items']:
        start, end = date_text(row.get('BEGIN_DE')), date_text(row.get('END_DE'))
        if not start or not end: dates_unknown += 1; continue
        if end < begin.replace('-','') or (args.end and start > args.end.replace('-','')): continue
        if args.free and '무료' not in str(row.get('PARTCPT_EXPN_INFO') or ''): continue
        if args.keyword and not any(args.keyword in str(row.get(f) or '') for f in ('TITLE','CATEGORY_NM','INST_NM','HOST_INST_NM')): continue
        if city:
            address = str(row.get('SIGUN_NM') or row.get('REFINE_ROADNM_ADDR') or row.get('ADDR') or '')
            text = ' '.join(str(row.get(f) or '') for f in ('TITLE','HOST_INST_NM','INST_NM'))
            if token not in address and token not in text: continue
            row = {**row,'city_match_basis':'address' if token in address else 'title_or_institution_text'}
        matches.append(row)
    matches.sort(key=lambda r:(date_text(r.get('BEGIN_DE')),str(r.get('TITLE') or '')))
    return {**result,'items':matches,'returned':len(matches),'matched':len(matches),
            'filters':{'city':city,'from':begin,'to':args.end,'free':args.free,'keyword':args.keyword},
            'city_filter_complete':False if city else None,'city_filter_mode':'explicit address/title/institution text' if city else None,
            'unknown_date_rows':dates_unknown,
            'note':'행사기간이 조회기간과 겹치는 자료입니다. 무료는 PARTCPT_EXPN_INFO에 무료라고 적힌 경우만 선택합니다. 원본에 표준 시군·주소 항목이 없어 --city는 제목·기관명에 도시가 명시된 결과이며 그 도시의 모든 행사를 보장하지 않습니다.'}


def parking(args):
    city = city_name(args.city)
    result = call('ParkingPlace',{'SIGUN_NM':city})
    matches = [r for r in result['items'] if not args.name or args.name in str(r.get('PARKPLC_NM') or '')]
    items = [{'name':r.get('PARKPLC_NM'),'city':r.get('SIGUN_NM'),
              'address':r.get('LOCPLC_ROADNM_ADDR') or r.get('LOCPLC_LOTNO_ADDR'),
              'spaces':r.get('PARKNG_COMPRT_PLANE_CNT'),'payment':r.get('CHRG_INFO'),
              'fees':{'base_minutes':r.get('PARKNG_BASIS_TM'),'base_charge':r.get('PARKNG_BASIS_USE_CHRG'),
                      'additional_minutes':r.get('ADD_UNIT_TM'),'additional_charge':r.get('ADD_UNIT_TM2_WITHIN_USE_CHRG'),
                      'day_pass_charge':r.get('DAY1_PARKTK_USE_CHRG'),'day_pass_application_hours':r.get('DAY1_PARKTK_CHRG_APPLCTN_TM'),'monthly':r.get('MT_CMMTICKT_WEEK_USE_CHRG')},
              'hours':{'weekday':[r.get('WKDAY_OPERT_BEGIN_TM'),r.get('WKDAY_OPERT_END_TM')],
                       'saturday':[r.get('SAT_OPERT_BEGIN_TM'),r.get('SAT_OPERT_END_TM')],
                       'holiday':[r.get('HOLIDAY_OPERT_BEGIN_TM'),r.get('HOLIDAY_OPERT_END_TM')]},
              'data_date':r.get('DATA_STD_DE'),'phone':r.get('CONTCT_NO'),
              'live_occupancy_available':False,'occupied':None,'available_spaces':None} for r in matches]
    return {**result,'items':items,'matched':len(items),'returned':len(items),'city':city,'name_filter':args.name,
            'note':'면수·요금·운영시간·주소의 기준일 자료입니다. 이 출처는 실시간 주차대수나 잔여면수를 제공하지 않습니다.'}


def dispatch(args):
    return {'events':events,'parking':parking}[args.action](args)


def registry():
    """Load the official, dated response-field index without network access."""
    import json
    from pathlib import Path
    path = Path(__file__).resolve().parent.parent / 'specs' / 'gg_services.json'
    return json.loads(path.read_text(encoding='utf-8'))


def resolve_service(identifier, data):
    matches = [s for s in data['services'] if identifier.casefold() in
               (s['infId'].casefold(), s['service_code'].casefold())]
    if not matches:
        raise APIError('not_found', '색인에서 데이터셋 ID 또는 서비스 코드를 찾지 못했습니다.')
    if len(matches) != 1:
        raise APIError('selection_required', '서비스 코드가 중복되어 데이터셋 ID를 지정해야 합니다.')
    return matches[0]



def facilities(args):
    """Join facility descriptions, fees, hours and permitted purposes by provider IDs."""
    from collections import defaultdict
    sources = ('TBGSSFACILITY', 'TBGSSLENDFEEINFO', 'TBGSSOPERATINGTIME',
               'TBGSSLENDPURPOSE', 'PublicFacilityOpening')
    records, source_info = {}, {}
    for code in sources:
        try:
            result = call(code, rows=1000)
            records[code] = result['items']
            dates = [date_text(row.get(field)) for row in result['items']
                     for field in ('DATA_STD_DE', 'UPD_DAY', 'LAST_UPD_DAY', 'REGIST_DAY', 'REGIST_DE')
                     if date_text(row.get(field))]
            source_info[code] = {'ok':True, 'resultCode':result['resultCode'],
                                 'scanned':result['scanned'], 'pages':result['pages'],
                                 'latest_date':max(dates) if dates else None,
                                 'source':result['source']}
        except APIError as exc:
            records[code] = []
            source_info[code] = {'ok':False,'latest_date':None,
                                 'error':{**exc.details, **exc.error()}}

    def key(row):
        return (str(row.get('INST_CD') or '').strip(), str(row.get('FACLT_CD') or '').strip())
    def make_lookup(code):
        result = defaultdict(list)
        for row in records[code]:
            if all(key(row)): result[key(row)].append(row)
        return result
    fees = make_lookup('TBGSSLENDFEEINFO')
    hours = make_lookup('TBGSSOPERATINGTIME')
    purposes = make_lookup('TBGSSLENDPURPOSE')
    items = []
    for r in records['TBGSSFACILITY']:
        k = key(r)
        items.append({'source':'TBGSSFACILITY','id':r.get('FACLT_SN'),
                      'name':r.get('SI_DESC'), 'city_reported':r.get('SIGUN_NM'),
                      'address':r.get('ADDR'), 'address_detail':r.get('DETAIL_ADDR'),
                      'kind':r.get('FACLT_DIV'), 'purpose':r.get('PURPOS'),
                      'fees':fees.get(k, []), 'hours':hours.get(k, []),
                      'purposes':purposes.get(k, []),
                      'application_method':r.get('RSVTN_METH'), 'application_link':r.get('HMPG_ADDR') or r.get('URL'),
                      'facility_date':r.get('UPD_DAY') or r.get('REGIST_DE'),
                      'institution_code':k[0], 'facility_code':k[1],
                      'open_to_public':r.get('OPENPUBL_YN'), 'eligibility':r.get('UTLZ_TARGET')})
    for r in records['PublicFacilityOpening']:
        items.append({'source':'PublicFacilityOpening','id':None,
                      'name':r.get('OPEN_FACLT_NM') or r.get('OPEN_PLC_NM'),
                      'city_reported':r.get('SIGUN_NM'),
                      'address':r.get('REFINE_ROADNM_ADDR') or r.get('REFINE_LOTNO_ADDR'),
                      'address_detail':None,'kind':r.get('OPEN_FACLT_TYPE_DIV_NM'),
                      'purpose':r.get('SUBFACLT_INFO'),
                      'fees':{'paid':r.get('PAYCHRG_USE_YN'), 'charge':r.get('USE_CHRG'),
                              'base_hours':r.get('USE_STD_TM'), 'extra_charge':r.get('EXCESS_USE_CHRG')},
                      'hours':{'weekday':[r.get('WKDAY_OPERT_BEGIN_TM'),r.get('WKDAY_OPERT_END_TM')],
                               'weekend':[r.get('WKEND_OPERT_BEGIN_TM'),r.get('WKEND_OPERT_END_TM')],
                               'closed':r.get('CLOSE_DE_INFO')},
                      'purposes':[], 'application_method':r.get('APLCATN_METH_DIV_NM'),
                      'application_link':r.get('HMPG_ADDR'), 'facility_date':r.get('DATA_STD_DE'),
                      'institution_code':None, 'facility_code':None, 'open_to_public':None, 'eligibility':None})
    kinds = {'체육':['체육','운동','축구','야구','풋살','농구','배드민턴','테니스','수영','게이트볼','탁구','족구','경기장','체력단련'],
             '회의실':['회의','미팅','세미나'], '강당':['강당','대강당','소강당','공연장'],
             '문화':['문화','공연','전시','예술','도서관']}
    requested_city = city_name(args.city) if args.city else None
    matches = []
    for item in items:
        addr = str(item.get('address') or '')
        match = re.search(r'([가-힣]+(?:시|군))(?:\s|$)', addr)
        addr_city = match.group(1) if match else None
        reported = str(item.get('city_reported') or '').strip() or None
        item['city'] = reported or addr_city
        item['address_city'] = addr_city
        item['city_address_conflict'] = bool(reported and addr_city and city_name(reported) != addr_city)
        if requested_city and requested_city not in (city_name(reported),addr_city): continue
        kind_text = ' '.join(str(item.get(k) or '') for k in ('name','kind','purpose'))
        kind_text += ' ' + ' '.join(str(r.get('LEND_PURPS_NM') or '') for r in item['purposes'])
        def kind_matches(word):
            if word == '운동':
                return bool(re.search(r'(?<![가-힣])운동|운동(?:장|시설|센터|기구|교실|기능)', kind_text))
            return word in kind_text
        if args.kind and not any(kind_matches(word) for word in kinds.get(args.kind,[args.kind])): continue
        text = kind_text + ' ' + ' '.join(str(item.get(k) or '') for k in ('address','address_detail'))
        if args.keyword and args.keyword not in text: continue
        matches.append(item)
    matches.sort(key=lambda x:(str(x['city'] or ''),str(x['name'] or '')))
    shown = matches if args.all else matches[:20]
    return {'items':shown,'matched':len(matches),'returned':len(shown),'truncated':len(matches)-len(shown),
            'complete':all(v['ok'] for v in source_info.values()),'sources':source_info,
            'filters':{'city':requested_city,'kind':args.kind,'keyword':args.keyword},
            'note':'시설과 신청 방법을 제공하며 실시간 예약 가능 자리나 접수 상태는 확인하지 않습니다. '
                   '날짜가 없는 자료는 최신 시점을 확인할 수 없습니다. 시군명과 주소가 다르면 city_address_conflict로 표시합니다.'}

def build_parser():
    parser = _common.Parser(description='경기데이터드림 서비스 검색·명세·조회')
    subs = parser.add_subparsers(dest='command', required=True)
    search = subs.add_parser('search'); search.add_argument('keyword'); search.add_argument('--category'); search.add_argument('--rows', type=int, default=10)
    info = subs.add_parser('info'); info.add_argument('identifier')
    query = subs.add_parser('call'); query.add_argument('service'); query.add_argument('--param', action='append', default=[]); query.add_argument('--rows', type=int, default=10)
    facility = subs.add_parser('facilities'); facility.add_argument('keyword', nargs='?'); facility.add_argument('--city'); facility.add_argument('--kind')
    return parser


def main():
    from _common import param_pairs
    args = build_parser().parse_args()
    args.all = _common.output_all()
    if args.command == 'facilities':
        return facilities(args)
    data = registry()
    context(module='gg', command=args.command, credential='none', source=PORTAL, action=PORTAL, license=None)
    if args.command == 'search':
        if args.rows < 1: raise APIError('invalid_params', '--rows는 양수여야 합니다.')
        keyword = args.keyword.casefold().replace(' ', '')
        if not keyword: raise APIError('invalid_params', '검색어를 입력하세요.')
        matches = [s for s in data['services'] if keyword in (s['name']+' '+s['service_code']+' '+s['infId']).casefold().replace(' ', '') and
                   (not args.category or args.category in (s['category'] or '') or args.category in (s['subcategory'] or ''))]
        items = [{k:s[k] for k in ('infId','name','category','subcategory','service_code','sample')} for s in matches[:args.rows]]
        result = {'query':args.keyword,'category':args.category,'totalCount':len(matches),'returned':len(items),'items':items,'provenance':data['provenance']}
    elif args.command == 'info':
        result = {'service':resolve_service(args.identifier, data),'provenance':data['provenance'],
                  'note':'queryable은 검색 가능 여부이며 필수 여부를 뜻하지 않습니다. KEY, Type, pIndex, pSize는 공통 인자입니다.'}
    else:
        if not 1 <= args.rows <= 1000: raise APIError('invalid_params', '--rows는 1부터 1000까지입니다.')
        service = resolve_service(args.service, data)
        params = param_pairs(args.param)
        queryable = {p['name'] for p in service['params'] if p['queryable']}
        invalid = sorted(set(params) - queryable)
        if invalid: raise APIError('invalid_params', '명세에 검색 인자로 등록되지 않았습니다: '+', '.join(invalid))
        result = call(service['service_code'], params, args.rows) if args.all else page(service['service_code'], params, args.rows)
        result['infId'] = service['infId']
        result['availability'] = 'no_data' if result['resultCode'] == 'INFO-200' else 'available'
        if not args.all: result['search_complete'] = result['returned'] >= result['totalCount']
    return result


if __name__ == '__main__':
    raise SystemExit(_common.run('gg', main))
