#!/usr/bin/env python3
"""Read Korean official public datasets through shared API credentials."""
import argparse
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from _common import APIError, Parser, env, credential, context, fetch, cache_path, run, operation_params, param_pairs, operation_registry
import datetime as dt
import difflib
import html
import io
import json
import math
from pathlib import Path
import re
import statistics
import sys
import xml.etree.ElementTree as ET
import zipfile

CATALOG = Path(__file__).resolve().parent.parent / 'catalog.json'
DART = 'https://opendart.fss.or.kr/api/'
KST = dt.timezone(dt.timedelta(hours=9))


def provider_message(code, message):
    text = f'제공기관 resultCode={code}, resultMsg={message or "(없음)"}'
    if str(code).lstrip('0') in ('10','11'): text += ' / 필수 파라미터 누락: --param 이름=값'
    return text


def weather_base(operation, now=None):
    now = now or dt.datetime.now(KST)
    if operation == 'getVilageFcst':
        published = now - dt.timedelta(minutes=10)
        hour = max((h for h in (2,5,8,11,14,17,20,23) if h <= published.hour), default=None)
        if hour is None: published -= dt.timedelta(days=1); hour = 23
        base = published.replace(hour=hour,minute=0,second=0,microsecond=0)
    else:
        base = now - dt.timedelta(minutes=45 if operation == 'getUltraSrtFcst' else 40)
        base = base.replace(minute=30 if operation == 'getUltraSrtFcst' else 0,second=0,microsecond=0)
    return {'base_date':base.strftime('%Y%m%d'),'base_time':base.strftime('%H%M')}

def dfs_grid(lat, lon):
    if not (-90 < lat < 90 and -180 <= lon <= 180):
        raise APIError('http_error','위도·경도 범위를 확인하세요.','weather --lat LAT --lon LON')
    rad = math.pi/180
    sn = math.log(math.cos(30*rad)/math.cos(60*rad)) / math.log(math.tan(math.pi/4+60*rad/2)/math.tan(math.pi/4+30*rad/2))
    sf = math.tan(math.pi/4+30*rad/2)**sn * math.cos(30*rad)/sn
    ro = (6371.00877/5)*sf / math.tan(math.pi/4+38*rad/2)**sn
    ra = (6371.00877/5)*sf / math.tan(math.pi/4+lat*rad/2)**sn
    theta = ((lon-126)*rad+math.pi) % (2*math.pi)-math.pi
    return math.floor(ra*math.sin(theta*sn)+43+0.5), math.floor(ro-ra*math.cos(theta*sn)+136+0.5)


def weather(args):
    if getattr(args, 'travel', None) or getattr(args, 'beach', None) or getattr(args, 'place', None) or getattr(args, 'days', None):
        import weather_extras
        if (args.travel or args.beach) and (args.place or args.days or args.lat is not None or args.nx is not None or args.lon is not None or args.ny is not None):
            raise APIError('invalid_params', '--travel/--beach는 지명·격자·--days와 함께 사용하지 않습니다.')
        if args.place and (args.lat is not None or args.nx is not None or args.lon is not None or args.ny is not None):
            raise APIError('invalid_params', '지명 또는 좌표 중 하나를 지정하세요.')
        if args.travel: return weather_extras.travel(args.travel)
        if args.beach: return weather_extras.beach(args.beach)
        return weather_extras.forecast(args)
    if args.lat is not None:
        if args.lon is None or args.ny is not None:
            raise APIError('http_error','--lat와 --lon을 함께 지정하세요.','weather --lat LAT --lon LON')
        nx,ny = dfs_grid(args.lat,args.lon)
    else:
        if args.ny is None or args.lon is not None:
            raise APIError('http_error','--nx와 --ny를 함께 지정하세요.','weather --nx NX --ny NY')
        nx,ny = args.nx,args.ny
    if not (1 <= nx <= 149 and 1 <= ny <= 253):
        raise APIError('http_error','기상청 DFS 격자 범위 밖입니다.','weather --help')
    now = dt.datetime.now(KST)
    observed_base = weather_base('getUltraSrtNcst',now)
    forecast_base = weather_base('getUltraSrtFcst',now)
    observed = data_call('WEATHER_SHORT','getUltraSrtNcst',{**observed_base,'nx':nx,'ny':ny},1000,1)
    forecast = data_call('WEATHER_SHORT','getUltraSrtFcst',{**forecast_base,'nx':nx,'ny':ny},1000,1)
    return {'grid':{'nx':nx,'ny':ny},'coordinates':{'lat':args.lat,'lon':args.lon},'timezone':'Asia/Seoul',
            'observations':{'request':observed_base,**observed},'forecast':{'request':forecast_base,**forecast},
            'category_units':{'T1H':'°C','RN1':'mm','REH':'%','VEC':'degree','WSD':'m/s','UUU':'m/s','VVV':'m/s','PTY':'provider code','SKY':'provider code','LGT':'provider code'},
            'attribution':'기상청','note':'5km 격자의 최근 발표 관측·초단기예보 원문입니다. 관측 기준시각과 예보 발표·예측시각은 구분합니다.'}


def need(name):
    return credential(name)


def request(url, params=None, headers=None, body=None):
    return fetch(url, params=params, headers=headers, body=body)


def xml_value(el):
    children = list(el)
    if not children:
        return (el.text or '').strip()
    result = {}
    for c in children:
        v = xml_value(c)
        if c.tag in result:
            if not isinstance(result[c.tag], list): result[c.tag] = [result[c.tag]]
            result[c.tag].append(v)
        else: result[c.tag] = v
    return result

def decode(raw):
    try: return json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        try: return {ET.fromstring(raw).tag: xml_value(ET.fromstring(raw))}
        except ET.ParseError: raise APIError('invalid_response','제공기관 응답이 JSON/XML 형식이 아닙니다.') from None

def datasets():
    return json.loads(CATALOG.read_text())


def registry_call(source, endpoint, values, output=None):
    spec = operation_registry('opendart' if source == 'dart' else source)
    operation = next((e for e in spec['endpoints'] if endpoint in (e['id'], e['url'].rsplit('/', 1)[-1])), None)
    if operation is None:
        raise APIError('not_found', '등록되지 않은 엔드포인트: ' + endpoint,
                       endpoints=[e['id'] for e in spec['endpoints']])
    auth = spec['auth']
    params = operation_params(operation, param_pairs(values) if values else None, {auth['name']: True})
    headers = {}
    if auth['type'] == 'header':
        headers[auth['name']] = need(auth['env'])
    else:
        params[auth['name']] = need(auth['env'])
    raw = request(operation['url'], params, headers)
    if raw.startswith(b'PK'):
        if output:
            Path(output).write_bytes(raw)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            return {'endpoint': operation['id'], 'format': 'zip',
                    'output': str(Path(output).resolve()) if output else None,
                    'files': [{'name': f.filename, 'bytes': f.file_size} for f in archive.infolist()]}
    result = decode(raw)
    if source == 'dart':
        status = str(result.get('status', ''))
        # Binary endpoints return XML errors instead of their normal archive.
        if not status and isinstance(result.get('result'), dict):
            result = result['result']; status = str(result.get('status', ''))
        if status != '000':
            raise APIError('not_found' if status == '013' else 'auth_error' if status in ('010','011','012','901') else 'http_error',
                           provider_message(status, result.get('message')), resultCode=status,
                           provider_message=result.get('message'))
    elif 'OutBlock_1' not in result:
        code = result.get('respCode') or result.get('code') or result.get('resultCode')
        message = result.get('respMsg') or result.get('message') or result.get('resultMsg')
        raise APIError('http_error', provider_message(code, message), resultCode=code, provider_message=message)
    return {'endpoint': operation['id'], **result}

def data_call(group, op, params, rows, page):
    record = next((x for x in datasets() if x['group'] == group), None)
    if not record: raise ValueError('Unknown group: ' + group)
    operation = next((o for o in record.get('operations', []) if isinstance(o, dict) and o['name'] == op), {})
    if record.get('style') == 'gg-openapi':
        import gg
        return gg.page(record['service_id'], params, int(rows), int(page))
    if group == 'TOUR_KOR': params = {'MobileOS':'ETC', 'MobileApp':'hanapi', '_type':'json', **params}
    if record.get('style') == 'seoul-openapi':
        import seoul
        return seoul.call(op, params, rows, page)
    if record.get('style') == 'seoul-subway':
        import seoul_subway
        return seoul_subway.call(op, params, rows, page)
    if group in ('WEATHER_MID', 'WEATHER_TOUR', 'WEATHER_BEACH'):
        import weather_extras
        params = {**weather_extras.defaults(group, op), **params}
    declared = {p['name'] for p in operation.get('params', [])}
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*', op): raise ValueError('Invalid operation')
    if group == 'WEATHER_SHORT': params = {**weather_base(op),**params}
    if group == 'KSD_SEC_DEPOSIT_STATS' and op == 'getCvreqStat' and 'schStdYymm' not in params:
        now = dt.datetime.now(KST)
        year,month = divmod(now.year*12+now.month-1-2,12)
        params = {**params,'schStdYymm':f'{year:04d}{month+1:02d}'}
    application = record.get('source') or next(iter(record.get('operation_sources') or []), None)
    context(application=application, action=application or 'https://www.data.go.kr/',
            license=record.get('license'))
    prefix = 'DATA_GO_KR_' + group + '_'
    base = operation.get('base_url') or record.get('base_url') or env(prefix+'ENDPOINT') or env(prefix+'BASE_URL')
    if not base: raise ValueError('Missing endpoint for ' + group)
    base = base.rstrip('/')
    context(source=base)
    # ENDPOINT may already contain the operation; replace it for other calls.
    if re.match(r'^get[A-Z]', base.rsplit('/', 1)[-1]): base = base.rsplit('/', 1)[0]
    key = env('DATA_GO_KR_KSD_OVERSEA_SERVICE_KEY') if group == 'KSD_OVERSEA_SERVICE' else None
    if key: context(credential='configured')
    key = (key or need('DATA_GO_KR_SERVICE_KEY')) if record.get('auth_required', True) else None
    if key is None: context(credential='none')
    fmt = env(prefix+'FORMAT') or record.get('format', '')
    key_param = next((n for n in declared if n.lower() == 'servicekey'),
                     record.get('operation_credential_params', {}).get(op, record.get('credential_param', 'serviceKey')))
    query = {key_param: key} if key is not None else {}
    paginated = bool({'pageNo', 'numOfRows'} & declared) if declared else record.get('pagination', True)
    if paginated:
        query.update(numOfRows=rows,pageNo=page)
    if record.get('style') == 'odcloud':
        query = {key_param: key, 'page': page, 'perPage': rows, 'returnType': 'JSON'}
    elif 'JSON' in fmt.upper() and record.get('format_param', 'resultType'):
        query[record.get('format_param', 'resultType')] = record.get('format_value', 'json')
    query.update(params)
    op_path = operation.get('path', op)
    try:
        if operation.get('method', record.get('method')) == 'POST':
            body = params.get('body')
            if body is None and op == 'status':
                numbers = params.get('b_no', '').split(',')
                if not numbers or any(not re.fullmatch(r'\d{10}', n) for n in numbers): raise ValueError('b_no must contain comma-separated 10-digit registration numbers')
                body = {'b_no': numbers}
            if body is None and 'businesses' in params:
                body = {'businesses': params['businesses']}
            if isinstance(body, str): body = json.loads(body)
            if not isinstance(body, dict):
                raise APIError('missing_params', '필수 파라미터 누락: body (JSON 객체)', missing_params=['body'])
            raw = request(base+'/'+op, {'serviceKey':key}, {'Content-Type':'application/json'}, json.dumps(body).encode())
            payload = decode(raw)
            return {'items':payload.get('data',[]),'totalCount':payload.get('match_cnt',0),'resultCode':payload.get('status_code'), 'license':record.get('license')}
        payload = decode(request(base + '/' + op_path, query))
    except ValueError as exc:
        if 'SERVICE_KEY_IS_NOT_REGISTERED' in str(exc) and record.get('state') == 'pending-application':
            raise APIError('not_applied', '이 데이터셋의 활용신청이 필요합니다.', record['source']) from None
        raise
    gateway_error = payload.get('OpenAPI_ServiceResponse', {}).get('cmmMsgHeader')
    if gateway_error:
        code = str(gateway_error.get('returnReasonCode', ''))
        message = gateway_error.get('returnAuthMsg') or gateway_error.get('errMsg')
        kind = 'not_applied' if record.get('state') == 'pending-application' and code in ('20','30') else 'auth_error' if code in ('20','21','30','31','32') else 'http_error'
        raise APIError(kind, provider_message(code, message), resultCode=code, provider_message=message)
    if record.get('style') == 'rda-mushroom':
        response = payload.get('document', payload).get('response', {})
        detail = 'header_view' in response
        header = response.get('header_view' if detail else 'header_list', {})
        code = str(header.get('resultCode', ''))
        if code != '1':
            raise APIError('http_error', provider_message(code, header.get('resultMsg')), resultCode=code)
        body = response.get('body_view' if detail else 'body_list') or {}
        values = body.get('result_view' if detail else 'result_list') or []
        items = values if isinstance(values, list) else [values]
        return {'items': items, 'totalCount': header.get('totalCount', len(items)),
                'resultCode': code, 'attribution': body.get('publishOrg')}
    if record.get('style') == 'seoul-bus':
        response = payload.get('ServiceResult', payload)
        header = response.get('msgHeader') or {}; code = str(header.get('headerCd', ''))
        if code != '0':
            raise APIError('not_found' if code == '4' else 'http_error', provider_message(code, header.get('headerMsg')), resultCode=code)
        body = response.get('msgBody') or {}; values = body.get('itemList') or []
        items = values if isinstance(values, list) else [values]
        return {'items': items, 'totalCount': len(items), 'resultCode': code, 'license': record.get('license')}
    if record.get('style') == 'epost':
        response = payload.get('NewAddressListResponse', {})
        header = response.get('cmmMsgHeader') or {}
        code = str(header.get('returnCode', ''))
        if code != '00':
            raise APIError('not_found' if code == '03' else 'http_error',
                           provider_message(code, header.get('errMsg')), resultCode=code)
        values = response.get('newAddressListAreaCd') or []
        return {'items': values if isinstance(values, list) else [values],
                'totalCount': header.get('totalCount', 0), 'resultCode': code}
    if record.get('style') == 'rda-grain':
        header = payload.get('response', {}).get('header', {})
        if str(header.get('resultCode')) == '002':
            return {'items': [], 'totalCount': 0, 'resultCode': '002',
                    'provider_message': header.get('resultMsg')}
    if record.get('style') == 'rra':
        body = payload.get('GetAuthStatusResponse', {})
        code = str(body.get('resultCode', ''))
        if code != '0000':
            raise APIError('http_error', provider_message(code, body.get('resultMsg')), resultCode=code)
        return {'items': [body], 'totalCount': 1, 'resultCode': code}
    if record.get('style') == 'ncs':
        info = payload.get('dataInfo') or {}
        code = str(info.get('code', ''))
        if code != '000':
            raise APIError('not_found' if '없' in str(info.get('message')) else 'http_error',
                           provider_message(code, info.get('message')), resultCode=code)
        values = payload.get('data') or []
        items = values if isinstance(values, list) else [values]
        return {'items': items, 'totalCount': info.get('totCnt', len(items)), 'resultCode': code}
    if record.get('style') == 'gg-bus':
        response = payload.get('response', payload)
        header = response.get('msgHeader', {}); code = str(header.get('resultCode', ''))
        if code != '0':
            raise APIError('not_found' if code == '4' else 'http_error',
                           provider_message(code, header.get('resultMessage')), resultCode=code)
        body = response.get('msgBody') or {}
        values = next((v for v in body.values() if isinstance(v, (dict, list))), [])
        return {'items': values if isinstance(values, list) else [values], 'resultCode': code,
                'totalCount': len(values) if isinstance(values, list) else 1, 'raw': response}
    if isinstance(payload.get('RESULT'), dict) and isinstance(payload['RESULT'].get('HEAD'), dict):
        head = payload['RESULT']['HEAD']
        code = str(head.get('resultCode', ''))
        if code not in ('00', '000', '0'):
            raise APIError('not_found' if group == 'INSURANCE_CERTIFICATE' and code == '10' else 'http_error',
                           provider_message(code,head.get('resultMsg')),
                           record.get('source'), resultCode=code, provider_message=head.get('resultMsg'))
        return {'items': payload['RESULT'].get('DATA', []), 'resultCode': code, 'license': record.get('license')}
    if record.get('style') == 'mofa' and 'response' not in payload:
        code = str(payload.get('resultCode', ''))
        if code not in ('0', '00') or not isinstance(payload.get('data'), list):
            raise APIError('auth_error' if code in ('20','21','30','31','401','403') else 'http_error',
                           provider_message(code, payload.get('resultMsg')), record['source'], resultCode=code)
        return {'items': payload['data'], 'totalCount': payload.get('matchCount', payload.get('totalCount')),
                'resultCode': code, 'license': record.get('license')}
    if record.get('style') == 'odcloud':
        if not isinstance(payload.get('data'), list):
            raise APIError('auth_error' if str(payload.get('code')) in ('-4','-401','401','403') else 'http_error',
                           '공공데이터포털 응답 코드를 확인하세요.', provider_code=payload.get('code'))
        return {'items': payload['data'], 'totalCount': payload.get('totalCount', 0),
                'matchCount': payload.get('matchCount', payload.get('totalCount', 0)),
                'license': record.get('license')}
    response = payload.get('response', payload)
    header = response.get('header', {}) if isinstance(response, dict) else {}
    body = response.get('body', {}) if isinstance(response, dict) else {}
    if not isinstance(header, dict): header = {}
    if not isinstance(body, dict): body = {}
    items = body.get('items', {}) if 'items' in body else body.get('item', [])
    if isinstance(items, dict) and 'items' in body: items = items.get('item', [])
    if not items: items = []
    elif not isinstance(items, list): items = [items]
    code = str(header.get('resultCode', ''))
    success_codes = ('00', '000', '0', '0000') if group == 'TOUR_KOR' else ('00', '000', '0')
    if code and code not in success_codes:
        message = str(header.get('resultMsg', ''))
        if record.get('state') == 'pending-application' and (code == '30' or 'SERVICE_KEY_IS_NOT_REGISTERED' in message): raise APIError('not_applied', '이 데이터셋의 활용신청이 필요합니다.', record['source'])
        no_data = group.startswith('KSD_') and 'NODATA' in message
        detail = provider_message(code,message)
        if no_data: detail += ' / 해당 조회조건의 자료가 없거나 아직 공개되지 않았습니다.'
        raise APIError('not_found' if no_data else 'auth_error' if code in ('20', '21', '30', '31') else 'http_error',
                       detail, resultCode=code,provider_message=message)
    return {'items': items, 'totalCount': body.get('totalCount', header.get('totalCount', len(items))), 'resultCode': code or None, 'license': env(prefix+'LICENSE') or record.get('license')}

PROCUREMENT_KINDS = {'물품': 'Thng', '용역': 'Servc', '공사': 'Cnstwk', '외자': 'Frgcpt'}


def procurement(args):
    try:
        begin, end = (dt.date.fromisoformat(d) for d in (args.begin, args.end))
        if (begin.isoformat(), end.isoformat()) != (args.begin, args.end):
            raise ValueError
    except ValueError:
        raise APIError('invalid_params', '--from과 --to는 YYYY-MM-DD 형식의 날짜를 지정하세요.') from None
    if not 0 <= (end - begin).days < 7:
        raise APIError('invalid_params', '--from부터 --to까지 시작일과 종료일을 포함해 최대 7일을 지정하세요.')
    if not 1 <= args.rows <= 20 or not 1 <= args.page <= 9999:
        raise APIError('invalid_params', '--rows는 1~20, --page는 1~9999를 지정하세요.')
    awards = args.command == 'procurement-awards'
    suffix = PROCUREMENT_KINDS[args.kind]
    if awards:
        group, op = 'PROCUREMENT_AWARDS', f'getScsbidListSttus{suffix}PPSSrch'
    else:
        group, op = 'PROCUREMENT_BIDS', f'getBidPblancListInfo{suffix}PPSSrch02'
    params = {'inqryDiv': '2' if awards else '1',
              'inqryBgnDt': begin.strftime('%Y%m%d') + '0000',
              'inqryEndDt': end.strftime('%Y%m%d') + '2359'}
    if args.keyword and args.keyword.strip():
        params['bidNtceNm'] = args.keyword.strip()
    result = data_call(group, op, params, args.rows, args.page)
    fields = {'notice_number': 'bidNtceNo', 'notice_revision': 'bidNtceOrd',
              'title': 'bidNtceNm', 'demanding_agency': 'dminsttNm'}
    if awards:
        fields.update(opened_at='rlOpengDt', registered_at='rgstDt', awarded_on='fnlSucsfDate',
                      winner='bidwinnrNm', award_amount_krw='sucsfbidAmt', award_rate_pct='sucsfbidRate')
    else:
        fields.update(posted_at='bidNtceDt', bidding_starts_at='bidBeginDt',
                      bidding_closes_at='bidClseDt', scheduled_opening_at='opengDt')
    # The foreign award search can return out-of-range dates when given a title.
    date_field = 'rlOpengDt' if awards else 'bidNtceDt'
    page_rows = result['items'][:args.rows]
    items = [{label: row.get(key) for label, key in fields.items()} for row in page_rows
             if args.begin <= str(row.get(date_field) or '')[:10] <= args.end]
    total = int(result['totalCount'])
    return {**result, 'items': items, 'totalCount': total,
            'kind': args.kind, 'keyword': params.get('bidNtceNm'), 'from': args.begin, 'to': args.end,
            'date_basis': '개찰일시' if awards else '공고게시일시', 'timezone': 'Asia/Seoul',
            'page': args.page, 'returned': len(items), 'excluded_date_rows': len(page_rows) - len(items),
            'truncated': total > len(page_rows), 'has_next_page': args.page * args.rows < total,
            'attribution': '조달청 나라장터'}


EXPORT_COLUMNS = ['전체', '반도체', '철강제품', '승용차', '석유제품', '무선통신기기', '선박', '자동차부품', '컴퓨터 주변기기', '정밀기기', '가전제품']


def travel_warning(args):
    country = args.country.strip()
    if not country:
        raise APIError('invalid_params', '한글 국가명 또는 ISO 2자리 국가코드를 지정하세요.')
    field = 'country_iso_alp2' if re.fullmatch('[A-Za-z]{2}', country) else 'country_nm'
    value = country.upper() if field == 'country_iso_alp2' else country
    rows, page = [], 1
    source = 'https://www.data.go.kr/data/15076237/openapi.do'
    try:
        while True:
            result = data_call('MOFA_TRAVEL_ALARM', 'getTravelAlarmList2', {f'cond[{field}::EQ]': value}, 100, page)
            rows.extend(result['items'])
            if len(result['items']) < 100:
                break
            page += 1
    except APIError as exc:
        if exc.code in ('key_missing', 'auth_error', 'not_applied'):
            raise APIError(exc.code, exc.message,
                           action='DATA_GO_KR_SERVICE_KEY 설정 및 외교부 국가·지역별 여행경보(15076237) 활용신청 승인·키 연결 확인: ' + source,
                           dependency='DATA_GO_KR_SERVICE_KEY + data.go.kr dataset 15076237 authorization', **exc.details) from None
        raise
    fetched_at = dt.datetime.now(KST).isoformat(timespec='seconds')
    if not rows:
        raise APIError('not_found', '해당 국가의 여행경보 조회 결과가 없습니다. 경보 없음으로 해석하지 마세요.',
                       action=source, country=value, fetched_at=fetched_at)
    warnings = [{'country': r.get('country_nm'), 'country_code': r.get('country_iso_alp2'),
                 'level': r.get('alarm_lvl'), 'regional_scope': r.get('region_ty'), 'regions': r.get('remark'),
                 'regional_exceptions_map': r.get('dang_map_download_url'),
                 'base_date': r.get('written_dt'), 'raw': r} for r in rows]
    return {'country_query': value, 'warnings': warnings, 'fetched_at': fetched_at,
            'source': source, 'regional_exception_names_available': any(r.get('remark') for r in rows),
            'note': 'regions는 제공기관이 적은 단계별 대상 지역입니다. 단계마다 지역이 다르므로 전국 단일 단계로 요약하지 마세요. 특별여행주의보 전체와 최신 상세는 위험지도와 https://www.0404.go.kr/ 국가정보에서 확인하세요. base_date는 제공기관 작성일이며 fetched_at은 조회시각입니다.'}


def number(value):
    value = str(value).replace(',', '').strip()
    return float(value) if '.' in value else int(value)


def air(args):
    if not args.sido.strip(): raise ValueError('sido')
    params = {'sidoName':args.sido,'ver':'1.3'}
    result = data_call('AIRKOREA','getCtprvnRltmMesureDnsty',params,1000,1)
    rows = list(result['items'])
    page = 2
    while len(rows) < int(result['totalCount'] or 0):
        more = data_call('AIRKOREA','getCtprvnRltmMesureDnsty',params,1000,page)
        if not more['items']: break
        rows.extend(more['items']); page += 1
    selected = [r for r in rows if r.get('stationName') == args.station] if args.station else rows
    resolution = {'query': args.station, 'method': 'exact_station' if args.station else 'sido'}
    if args.station and not selected:
        source = 'https://www.airkorea.or.kr/web/stationInfo?pMENU_NO=93'
        page_text = request(source).decode('utf-8', errors='replace')
        addresses = {}
        for name, address in re.findall(r'<span class="cen">(.*?)</span>\s*</div>\s*<div>(.*?)<button', page_text, re.S):
            address = html.unescape(re.sub(r'<[^>]+>', '', address)).strip()
            # Match administrative address tokens, not arbitrary road-name substrings.
            if any(args.station == token or args.station + suffix == token
                   for token in address.split()[:4] for suffix in ('시', '군', '구')):
                addresses[html.unescape(name).strip()] = address
        selected = [r for r in rows if r.get('stationName') in addresses]
        resolution.update(method='official_station_address', source=source,
                          stations=[{'name': r['stationName'], 'address': addresses[r['stationName']]} for r in selected])
    resolution['stations_used'] = [r.get('stationName') for r in selected]
    result['station_resolution'] = resolution
    result['scanned'] = len(rows)
    result['items'] = selected
    result['matched'] = len(result['items'])
    result['search_complete'] = len(rows) >= int(result['totalCount'] or 0)
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    forecast = data_call('AIRKOREA','getMinuDustFrcstDspth',{'searchDate':today},100,1)
    latest = {}
    for row in forecast['items']:
        if row.get('informData') != today: continue
        code = row.get('informCode','')
        issued = tuple(int(n) for n in re.findall(r'\d+',str(row.get('dataTime',''))))
        if code not in latest or issued > latest[code][0]: latest[code] = (issued,row)
    result['today_forecast'] = {'date':today,'timezone':'Asia/Seoul',
                                'items':[entry[1] for entry in latest.values()],
                                'publications_returned':len(forecast['items']),
                                'resultCode':forecast['resultCode']}
    result['units'] = {'pm10Value':'ug/m3','pm25Value':'ug/m3','so2Value':'ppm','coValue':'ppm','o3Value':'ppm','no2Value':'ppm'}
    result['grade_fields'] = {'khaiGrade':'통합대기환경지수','pm10Grade':'PM10 24시간 등급','pm25Grade':'PM2.5 24시간 등급',
                              'pm10Grade1h':'PM10 1시간 등급','pm25Grade1h':'PM2.5 1시간 등급'}
    result['source'] = 'https://www.data.go.kr/data/15073861/openapi.do'
    result['attribution'] = '한국환경공단 에어코리아'
    result['note'] = '제공기관의 잠정 측정값·등급·상태 플래그와 예보 원문을 유지합니다. 예보는 전국 통보문이며, 측정소 필터는 실시간 측정값에만 적용됩니다.'
    return result


def weather_alerts(args):
    if args.stn:
        raise APIError('http_error','getPwnStatus는 지점 필터를 지원하지 않습니다.',
                       'krdata.py call WEATHER_ALERTS getWthrWrnList --param stnId='+args.stn)
    result = data_call('WEATHER_ALERTS','getPwnStatus',{},100,1)
    result['scope'] = 'nationwide'
    result['period'] = 'provider_past_7_days'
    result['attribution'] = '기상청'
    result['note'] = '특보·예비특보 현황 원문(t6/t7/other)과 발표·발효시각(tmFc/tmEf)을 함께 확인하세요. 이전 발표도 포함할 수 있으며 빈 항목을 특보 없음으로 해석하지 않습니다.'
    return result


def complex_name(value):
    value = re.sub(r'\s+', '', str(value)).casefold()
    value = re.sub(r'^.*?마을', '', value)
    value = re.sub(r'(\d+)(?:차|단지)', r'\1', value)
    return re.sub(r'아파트$', '', value)


def apt_complex(args):
    if args.sigungu and not re.fullmatch(r'\d{5}', args.sigungu): raise ValueError('sigungu')
    if not args.query.strip(): raise ValueError('query')
    operation = 'getSigunguAptList4' if args.sigungu else 'getTotalAptList4'
    params = {'sigunguCode':args.sigungu} if args.sigungu else {}
    result = data_call('APARTMENT_COMPLEX_LIST', operation, params, 1000, 1)
    rows = list(result['items'])
    page = 2
    while len(rows) < int(result['totalCount'] or 0):
        more = data_call('APARTMENT_COMPLEX_LIST', operation, params, 1000, page)
        if not more['items']: break
        rows.extend(more['items']); page += 1
    query = complex_name(args.query)
    matches = [r for r in rows if query and query in complex_name(r.get('kaptName',''))]
    exact = [r for r in matches if query == complex_name(r.get('kaptName',''))]
    closest = sorted(rows, key=lambda r: difflib.SequenceMatcher(None, query, complex_name(r.get('kaptName',''))).ratio(), reverse=True)[:5] if not matches else []
    selected = exact[0] if len(exact) == 1 else matches[0] if len(matches) == 1 else None
    if len(rows) < int(result['totalCount'] or 0): selected = None
    result.update(items=matches, matched=len(matches), searched=len(rows), closest_candidates=closest,
                  search_complete=len(rows) >= int(result['totalCount'] or 0),
                  selected=selected, basic=None, detail=None,
                  selection_required=bool(matches) and selected is None)
    if selected:
        params = {'kaptCode':selected['kaptCode']}
        result['basic'] = data_call('APARTMENT_COMPLEX_BASIC','getAphusBassInfoV5',params,10,1)
        result['detail'] = data_call('APARTMENT_COMPLEX_BASIC','getAphusDtlInfoV5',params,10,1)
        result['transaction_region'] = str(selected.get('bjdCode',''))[:5] or None
    result['sources'] = {r['group']:r['source'] for r in datasets() if r['group'] in ('APARTMENT_COMPLEX_LIST','APARTMENT_COMPLEX_BASIC')}
    return result


def apt_costs(args):
    if not re.fullmatch(r'[A-Za-z0-9]+', args.kapt_code): raise ValueError('kaptCode')
    if not re.fullmatch(r'\d{6}', args.month): raise ValueError('month')
    dt.datetime.strptime(args.month,'%Y%m')
    record = next(r for r in datasets() if r['group'] == 'APARTMENT_COMMON_FEES')
    costs = []
    for operation in record['operations']:
        operation = operation['name'] if isinstance(operation, dict) else operation
        result = data_call(record['group'],operation,{'kaptCode':args.kapt_code,'searchDate':args.month},10,1)
        fields = record['cost_fields'][operation]
        amounts = []
        for row in result['items']:
            values = {}
            for field in fields:
                try: values[field] = number(row[field]) if str(row.get(field,'')).strip() else None
                except (ValueError,KeyError,TypeError): values[field] = None
            amounts.append(values)
        values = [v for row in amounts for v in row.values()]
        available = [v for v in values if v is not None]
        complete = len(amounts) == 1 and len(available) == len(fields)
        costs.append({'operation':operation,'label':record['operation_labels'][operation],
                      'field_labels':fields,'raw':result['items'],'amounts':amounts,
                      'subtotal':sum(available) if complete else None,
                      'available_sum':sum(available) if available else None,'complete':complete,
                      'resultCode':result['resultCode']})
    available = [r['available_sum'] for r in costs if r['available_sum'] is not None]
    complete = all(r['complete'] for r in costs)
    return {'kaptCode':args.kapt_code,'month':args.month,'costs':costs,
            'sum':sum(r['subtotal'] for r in costs) if complete else None,
            'available_sum':sum(available) if available else None,'complete':complete,
            'unit':'KRW', 'unit_label':'원', 'amount_scope':'complex_common_management_total',
            'unit_source':'https://www.k-apt.go.kr/cmmn/manualFileDownload.do?menuTp=09#page=42',
            'unit_basis':'한국부동산원 K-apt 시스템 매뉴얼42쪽 공용관리비 등록화면: 발생금액(원). API 스키마 자체는 단위 미기재.',
            'note':'단위는 원이며 단지 전체 공용관리비17개 항목의 합계입니다. 개별 세대 고지액이 아니며 개별사용료·장기수선충당금은 포함하지 않습니다. 누락값은0으로 추정하지 않습니다.',
            'license':record['license'],'source':record['source']}


def food_nutrition(row):
    amounts = {}
    for name,field in [('energy_kcal','AMT_NUM1'),('protein_g','AMT_NUM3'),('fat_g','AMT_NUM4'),('carbohydrate_g','AMT_NUM6')]:
        try: amounts[name] = number(row[field]) if row.get(field) not in (None, '') else None
        except (ValueError,KeyError): amounts[name] = None
    reference = str(row.get('SERVING_SIZE') or '').strip()
    serving = next((str(row[key]).strip() for key in ('NUTRI_AMOUNT_SERVING','DISH_ONE_SERVING') if row.get(key) is not None and str(row[key]).strip()), '')
    def quantity(value):
        found = re.findall(r'(?<![\w.])(\d+(?:\.\d+)?)\s*(g|ml)(?![a-zA-Z])', value, re.I)
        return (float(found[0][0]),found[0][1].lower()) if len(found)==1 else None
    base,portion = quantity(reference),quantity(serving)
    per_serving = None
    if base and portion and base[0] > 0 and base[1] == portion[1]:
        per_serving = {k:round(v*portion[0]/base[0],6) if v is not None else None for k,v in amounts.items()}
    return {'reference_amount':reference or None,'per_reference':amounts,
            'serving_reference':serving or None,'per_serving':per_serving,
            'per_serving_status':'calculated_from_provider_quantities' if per_serving is not None else 'unavailable_without_compatible_quantity_units'}


def transaction_summary(rows, rental=False):
    bands = [('≤60㎡',60), ('60–85㎡',85), ('85–102㎡',102), ('102–135㎡',135), ('>135㎡',float('inf'))]
    grouped = {}; dates = []; cancelled = 0
    def amount(row, field):
        try: return number(row[field]) if str(row.get(field,'')).strip() else None
        except (ValueError,TypeError,KeyError): return None
    for row in rows:
        try: dates.append(dt.date(int(row['dealYear']),int(row['dealMonth']),int(row['dealDay'])).isoformat())
        except (ValueError,TypeError,KeyError): pass
        if str(row.get('cdealType') or '').strip() or str(row.get('cdealDay') or '').strip(): cancelled += 1
        area = amount(row,'excluUseAr')
        band = next((label for label,maximum in bands if area <= maximum),'unknown') if area is not None else 'unknown'
        grouped.setdefault(band,[]).append(row)
    def stats(records,field):
        values = [value for row in records if (value := amount(row,field)) is not None]
        return {'count':len(values), 'min':min(values), 'median':statistics.median(values), 'max':max(values)} if values else {'count':0,'min':None,'median':None,'max':None}
    summaries = {}
    for band in [label for label,_ in bands]+['unknown']:
        if band not in grouped: continue
        records = grouped[band]
        item = {'count':len(records)}
        if rental:
            item.update(deposit=stats(records,'deposit'),monthly_rent=stats(records,'monthlyRent'),
                        jeonse_count=sum(amount(r,'monthlyRent') == 0 for r in records),
                        monthly_rent_count=sum((amount(r,'monthlyRent') or 0) > 0 for r in records))
        else: item['price'] = stats(records,'dealAmount')
        summaries[band] = item
    return {'count':len(rows), 'latest_contract_date':max(dates,default=None), 'by_area_band':summaries,
            'area_unit':'㎡', 'amount_unit':'만원', 'amount_unit_source':'https://www.data.go.kr/data/'+('15126474' if rental else '15126469')+'/openapi.do',
            'cancelled_records':cancelled,
            'note':'필터 적용 후 전체 조회행의 통계입니다. 면적구간은 상한 포함(60초과~85이하 등)이며 누락 금액은 통계에서 제외합니다. 해제 신고행도 원문대로 포함하며 그 건수를 별도 표시합니다. 전세·월세가 섞인 보증금/월세 중앙값은 동일 주택 조건의 시세가 아닙니다.'}


def bizinfo_deadline(value):
    found = re.findall(r'\d{4}-\d{2}-\d{2}', str(value or ''))
    if len(found) == 2:
        return found[0], found[1]
    return None, None


def bizinfo_text(value):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', str(value or '')))).strip()


def bizinfo(args):
    if args.deadline:
        dt.datetime.strptime(args.deadline, '%Y-%m-%d')
    if args.rows is not None and not 1 <= args.rows <= 100:
        raise ValueError('rows')
    params = {}
    if args.hashtag:
        params['hashtags'] = args.hashtag
    want_pool = 200 if (args.keyword or args.field or args.region or args.deadline) else (args.rows or 10)
    pool, page, fetched, total = [], 1, 0, None
    while len(pool) < want_pool and page <= 5:
        result = data_call('BIZINFO', 'pblancBsnsService', dict(params), 100, page)
        batch = result.get('items') or []
        fetched += 1
        if total is None:
            total = int(result.get('totalCount') or 0)
        if not batch:
            break
        pool.extend(batch)
        if len(pool) >= total:
            break
        page += 1
    keyword = (args.keyword or '').strip()
    dropped_unparseable = 0
    matched = []
    for row in pool:
        summary = bizinfo_text(row.get('bsnsSumryCn'))
        haystack = ' '.join([str(row.get('pblancNm') or ''), summary,
                             str(row.get('hashtags') or ''), str(row.get('pldirSportRealmLclasCodeNm') or '')])
        if keyword and keyword not in haystack:
            continue
        if args.field and args.field not in str(row.get('pldirSportRealmLclasCodeNm') or ''):
            continue
        if args.region and args.region not in str(row.get('jrsdInsttNm') or '') and args.region not in str(row.get('hashtags') or ''):
            continue
        begin, end = bizinfo_deadline(row.get('reqstBeginEndDe'))
        if args.deadline:
            if end is None:
                dropped_unparseable += 1
                continue
            if end < args.deadline:
                continue
        matched.append({
            'title': row.get('pblancNm'),
            'url': row.get('pblancUrl'),
            'id': row.get('pblancId'),
            'field': row.get('pldirSportRealmLclasCodeNm'),
            'target': row.get('trgetNm'),
            'region': row.get('jrsdInsttNm'),
            'organizer': row.get('excInsttNm'),
            'period': row.get('reqstBeginEndDe'),
            'deadline': end,
            'summary': summary,
            'hashtags': row.get('hashtags'),
            'created': row.get('creatPnttm'),
        })
    result = {
        'items': matched[:args.rows or 10],
        'matched': len(matched),
        'returned': min(len(matched), args.rows or 10),
        'scanned': len(pool),
        'pages_fetched': fetched,
        'totalCount': total,
        'dropped_unparseable_period': dropped_unparseable,
        'filters': {'keyword': args.keyword, 'field': args.field, 'region': args.region,
                    'deadline': args.deadline, 'hashtag': args.hashtag},
        'source': 'https://www.data.go.kr/data/15157820/openapi.do',
        'official': 'https://www.bizinfo.go.kr/',
        'attribution': '기업마당(Bizinfo) · 중소벤처기업부',
        'license': 'KOGL 유형3: 출처 표시·변경 금지 (HTML 태그만 제거, 원문 변경 없음)',
        'note': ('최신 등록순 스캔 풀에서 조건 필터링합니다. keyword/field/region은 클라이언트 포함 검색, '
                 'hashtag만 서버 필터입니다. deadline은 접수마감일(기간 끝) 기준 이후 공고만 남깁니다.'),
    }
    return result


def named_public(args):
    if args.command == 'catalog-search':
        params = {'cond['+args.field+'::LIKE]': args.query}
        if args.api_type: params['cond[api_type::EQ]'] = args.api_type
        result = data_call('PORTAL_CATALOG', 'open-data-list', params, args.rows, 1)
        result['items'] = [{'id': r.get('list_id'), 'title': r.get('title'), 'org': r.get('org_nm'),
                            'api_type': r.get('api_type'), 'updated_at': r.get('updated_at'),
                            'url': 'https://www.data.go.kr/data/'+str(r.get('list_id'))+('/openapi.do' if r.get('api_type') else '/fileData.do')}
                           for r in result['items']]
        return result
    if args.command == 'export10':
        for value in (args.begin, args.end): dt.datetime.strptime(value, '%Y%m')
        if args.begin > args.end: raise ValueError('range')
        result = data_call('CUSTOMS_EXPORT10','getPrlstMmUtPrviExpAcrs',{'strtYymm':args.begin,'endYymm':args.end},100,1)
        for row in result['items']:
            row['amounts_thousand_usd'] = {}
            for i,label in enumerate(EXPORT_COLUMNS):
                key = 'itemUsdAmt'+str(i).zfill(2)
                if row.get(key) not in (None, ''):
                    row[key] = number(row[key]); row['amounts_thousand_usd'][label] = row[key]
        result['currency'] = 'USD'; result['unit'] = 'thousand'
        return result
    if args.command == 'drug':
        return data_call('DRUG_INFO','getDrbEasyDrugList',{'itemName':args.name},10,1)
    if args.command == 'benefits':
        return data_call('GOV_BENEFITS','serviceList',{'cond[서비스명::LIKE]':args.query},10,1)
    if args.command == 'bizinfo':
        return bizinfo(args)
    if args.command in ('apt-trades','apt-rents','apt-presale-trades'):
        if not re.fullmatch(r'\d{5}',args.region): raise ValueError('region')
        dt.datetime.strptime(args.month,'%Y%m')
        groups = {'apt-trades':('APT_TRADE_DETAIL','getRTMSDataSvcAptTradeDev') if getattr(args,'detail',False) else ('APT_TRADE','getRTMSDataSvcAptTrade'),
                  'apt-rents':('APT_RENT','getRTMSDataSvcAptRent'),
                  'apt-presale-trades':('APT_PRESALE_TRADE','getRTMSDataSvcSilvTrade')}
        group,operation = groups[args.command]
        params = {'LAWD_CD':args.region,'DEAL_YMD':args.month}
        result = data_call(group,operation,params,1000,1)
        total = int(result['totalCount'] or 0)
        page = 1; fetched = 0; unique = {}
        while True:
            batch = result['items'] if page == 1 else more['items']
            fetched += len(batch)
            before = len(unique)
            # Preserve identical legitimate contracts within one provider page.
            # Cross-page overlap is identified by all raw fields plus that row's
            # occurrence number in the page; these feeds expose no contract ID.
            occurrences = {}
            for row in batch:
                identity = json.dumps(row, sort_keys=True, ensure_ascii=False)
                occurrences[identity] = occurrences.get(identity, 0) + 1
                unique[(identity, occurrences[identity])] = row
            if len(unique) >= total: break
            if not batch or (page > 1 and len(unique) == before): break
            page += 1
            more = data_call(group,operation,params,1000,page)
            total = max(total, int(more['totalCount'] or 0))
        returned = len(unique)
        if returned < total:
            raise APIError('http_error','전체 실거래 자료를 받지 못했습니다.',
                           '같은 지역·월의 제공기관 totalCount와 페이지 응답을 확인하세요.',
                           returned=returned,totalCount=total,raw_returned=fetched,pages=page)
        result.update(items=list(unique.values()),totalCount=total,returned=returned,
                      raw_returned=fetched,duplicates_removed=fetched-returned,pages=page,
                      complete=True,name_filter=args.name)
        if args.name is not None:
            result['items'] = [row for row in result['items'] if args.name in str(row.get('aptNm') or '')]
        result['matched'] = len(result['items'])
        if args.command in ('apt-trades','apt-rents'):
            summary = transaction_summary(result['items'], rental=args.command == 'apt-rents')
            return {'summary':summary, **result}
        return result
    if args.command == 'applyhome':
        if args.begin: dt.date.fromisoformat(args.begin)
        if args.end: dt.date.fromisoformat(args.end)
        if args.begin and args.end and args.begin > args.end: raise ValueError('date range')
        result = data_call('APPLYHOME','getAPTLttotPblancDetail',{},1000,1)
        rows = list(result['items']); total = int(result.get('matchCount', result['totalCount']) or 0); page = 1
        while len(rows) < total:
            page += 1
            more = data_call('APPLYHOME','getAPTLttotPblancDetail',{},1000,page)
            if not more['items']: break
            rows.extend(more['items'])
        matches = [r for r in rows if (not args.begin or str(r.get('RCRIT_PBLANC_DE','')) >= args.begin)
                   and (not args.end or str(r.get('RCRIT_PBLANC_DE','')) <= args.end)
                   and (not args.region or r.get('SUBSCRPT_AREA_CODE_NM') == args.region)]
        result.update(items=matches,matchCount=len(matches),scanned=len(rows),pages=page,
                      search_complete=len(rows)>=total,filters={'from':args.begin,'to':args.end,'region':args.region})
        if not matches: result['note'] = f"전체 공고 {len(rows)}건을 검색했으며 지정한 공고일·지역에 맞는 결과가 없습니다."
        return result
    if args.command == 'cosmetics':
        if args.ingredients:
            from public_lookups import cosmetics_ingredients
            return cosmetics_ingredients(args)
        return data_call('COSMETICS_PRODUCTS','getRptPrdlstInq01',{'item_name':args.name},10,1)
    if args.command == 'food':
        result = data_call('FOOD_NUTRIENTS','getFoodNtrCpntDbInq03',{'FOOD_NM_KR':args.name},10,1)
        for row in result['items']: row['nutrition'] = food_nutrition(row)
        return result
    result = data_call('EMPLOYMENT_SANJAE','getEopjongSjBoheomTariffPyoPstateList',{},1000,1)
    total = int(result['totalCount'] or 0)
    page = 2
    while len(result['items']) < total:
        more = data_call('EMPLOYMENT_SANJAE','getEopjongSjBoheomTariffPyoPstateList',{},1000,page)
        if not more['items']: break
        result['items'].extend(more['items']); page += 1
    scanned = len(result['items'])
    latest_year = max((str(r.get('jyFromDt','')) for r in result['items']), default=None)
    selected_year = args.year or latest_year
    result['items'] = [r for r in result['items'] if str(r.get('jyFromDt','')) == selected_year]
    if args.query:
        normalize = lambda value:re.sub(r'[\s·ㆍ.,]+', '', str(value or ''))
        aliases = {'음식점':'음식 및 숙박업','식당':'음식 및 숙박업','요식업':'음식 및 숙박업',
                   '카페':'음식 및 숙박업','호텔':'음식 및 숙박업','펜션':'음식 및 숙박업',
                   '여관':'음식 및 숙박업','도소매':'도.소매 및 소비자용품수리업',
                   '도매':'도.소매 및 소비자용품수리업','소매':'도.소매 및 소비자용품수리업'}
        resolved = aliases.get(normalize(args.query), args.query)
        terms = [normalize(word) for word in resolved.split() if word != '및']
        candidates = result['items']
        def matches(row):
            text = normalize(' '.join(str(row.get(k,'')) for k in ('eopjongLevel1','eopjongLevel2','sjEopjongNm1','sjEopjongCd')))
            return all(term in text for term in terms)
        result['items'] = [r for r in candidates if matches(r)]
        if resolved != args.query:
            exact_category = [r for r in result['items'] if normalize(r.get('sjEopjongNm1')) == normalize(resolved)]
            if exact_category: result['items'] = exact_category
        result['industry_query'] = {'input':args.query, 'resolved':resolved, 'synonym_applied':resolved != args.query}
        if not result['items']:
            categories = {str(r.get(k) or '') for r in candidates for k in ('eopjongLevel2','sjEopjongNm1') if r.get(k)}
            result['closest_categories'] = sorted(categories, key=lambda value:(-difflib.SequenceMatcher(None,normalize(args.query),normalize(value)).ratio(),value))[:5]
    if args.query:
        needle = normalize(resolved)
        def rank(row):
            names = [normalize(row.get(k)) for k in ('eopjongLevel1','eopjongLevel2','sjEopjongNm1','sjEopjongCd')]
            if needle in names: return 0
            detailed_match = all(term in names[2] for term in terms)
            if any(all(term in value for term in terms) for value in names[:2]): return 1 if detailed_match else 2
            return 3 if detailed_match else 4
        result['items'].sort(key=lambda r:(rank(r), str(r.get('sjEopjongCd') or '')))
        result['ranked_by'] = 'exact industry, matching major and detailed industry, major group, detailed-only substring'
    else:
        result['items'].sort(key=lambda r: (str(r.get('jyFromDt','')), str(r.get('sjEopjongCd',''))), reverse=True)
    result.update(scanned=scanned, selected_year=selected_year, latest_available_year=latest_year)
    result['matched'] = len(result['items'])
    result['latest_returned_year'] = max((str(r.get('jyFromDt','')) for r in result['items']), default=None)
    if selected_year == '2026':
        source = 'https://www.law.go.kr/LSW/flDownload.do?flSeq=160837293&bylClsCd=200203'
        result['rate_unit'] = {'denominator':1000, 'label':'천분율(‰)', 'source':source,
                               'basis':'2026년도 사업종류별 산재보험료율 별지: 단위 천분율(‰)', 'confirmed_year':'2026'}
        for row in result['items']:
            try: value = number(row['jyYoyul'])
            except (ValueError,TypeError,KeyError): continue
            row.update(rate_percent=value/10, rate_display=f'1,000분의 {value:g} ({value/10:g}%)')
        result['note'] = 'jyYoyul은 원문 값이며2026년도 고시 별지의 천분율로 환산 표시합니다. 사업종류별 요율이며 별도 출퇴근재해 요율이나 개별 사업장 특례를 합산한 최종 부과요율이 아닙니다.'
    else:
        result['rate_unit'] = {'confirmed':False, 'note':'이 적용연도 고시의 단위를 확인하지 않아 원문 요율을 유지합니다.'}
        result['note'] = '적용년도(jyFromDt)와 요율(jyYoyul)은 원문 값입니다. 이 연도 고시의 단위는 확인되지 않았습니다.'
    return result


# FSC has no sector subdivision (SECT_TP_NM). Never invent it or replace missing prices by 0.
DAILY_FIELDS = {
    'BAS_DD': 'basDt', 'ISU_CD': 'srtnCd', 'ISU_NM': 'itmsNm', 'MKT_NM': 'mrktCtg',
    'TDD_CLSPRC': 'clpr', 'CMPPREVDD_PRC': 'vs', 'FLUC_RT': 'fltRt', 'TDD_OPNPRC': 'mkp',
    'TDD_HGPRC': 'hipr', 'TDD_LWPRC': 'lopr', 'ACC_TRDVOL': 'trqu', 'ACC_TRDVAL': 'trPrc',
    'MKTCAP': 'mrktTotAmt', 'LIST_SHRS': 'lstgStCnt',
}


def krx_daily(market, date):
    """Keep the old KRX daily envelope, but read every FSC page for this date and exchange."""
    if not re.fullmatch(r'\d{8}', date):
        raise ValueError('date')
    dt.datetime.strptime(date, '%Y%m%d')
    exchange = {'stk': 'KOSPI', 'ksq': 'KOSDAQ', 'knx': 'KONEX'}[market]
    params = {'resultType': 'json', 'basDt': date, 'mrktCls': exchange}
    rows, seen = [], set()
    page = 1
    while True:
        result = data_call('FSC_STOCK_PRICE', 'getStockPriceInfo_V2', params, 1000, page)
        batch = result['items']
        if not result['resultCode'] or any(r.get('basDt') != date or r.get('mrktCtg') != exchange
                                           or not r.get('srtnCd') for r in batch):
            raise APIError('invalid_response', '금융위원회 응답의 시장·날짜·종목코드를 확인할 수 없습니다.')
        rows.extend(batch)
        seen.update(r['srtnCd'] for r in batch)
        total = int(result['totalCount'])
        if len(seen) != len(rows) or len(rows) > total or (not batch and len(rows) < total):
            raise APIError('invalid_response', '금융위원회 시세 페이지가 중복되거나 누락됐습니다.')
        if len(rows) == total:
            break
        page += 1
    output = {'provider': 'FSC_STOCK_PRICE', 'totalCount': total, 'pages': page,
              'OutBlock_1': [{**{k: r.get(v) for k, v in DAILY_FIELDS.items()}, 'SECT_TP_NM': None}
                             for r in rows]}
    if not rows:
        output['notice'] = 'No daily rows returned; same-day data may not yet be published. Confirm the trading date and provider availability.'
    return output


def dart_corp(name, code):
    if code: return code
    if not name: raise ValueError('Supply --corp-code or --name')
    path = cache_path('dart/corpCode.xml')
    if not path.exists() or dt.datetime.now().timestamp() - path.stat().st_mtime > 7*86400:
        raw = request(DART+'corpCode.xml', {'crtfc_key': need('OPEN_DART_API_KEY')})
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z: xml = z.read('CORPCODE.xml')
            ET.fromstring(xml)
        except (zipfile.BadZipFile, KeyError, ET.ParseError): raise ValueError('OpenDART corpCode response invalid') from None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(xml)
    found = [x for x in ET.parse(path).getroot().findall('list') if x.findtext('corp_name') == name]
    if len(found) != 1: raise ValueError('Company name matches ' + str(len(found)) + ' corporations; specify --corp-code')
    return found[0].findtext('corp_code')

def build_parser():
    parser = Parser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    subs.add_parser('datasets')
    subs.add_parser('ops').add_argument('group')
    nps=subs.add_parser('nps'); nps_id=nps.add_mutually_exclusive_group(required=True); nps_id.add_argument('--bno'); nps_id.add_argument('--name')
    profile=subs.add_parser('company-profile');identity=profile.add_mutually_exclusive_group(required=True);identity.add_argument('--bno');identity.add_argument('--name')
    exm=subs.add_parser('exams');exm.add_argument('--name');exm.add_argument('--year',help='YYYY; default current and next year')
    for command in ('bus-stations','bus-routes'):
        subs.add_parser(command).add_argument('keyword')
    ba=subs.add_parser('bus-arrival');ba.add_argument('--station',required=True);ba.add_argument('--route');ba.add_argument('--toward')
    hs=subs.add_parser('hospitals');hs.add_argument('--region',help='시도명 또는 HIRA sidoCd');hs.add_argument('--city',help='시군구명 또는 HIRA sgguCd');hs.add_argument('--department',help='진료과목명 또는 HIRA dgsbjtCd');hs.add_argument('--name');hs.add_argument('--rows',type=int,default=20)
    np=subs.add_parser('nonpay-fees');np.add_argument('--item');np.add_argument('--codes',action='store_true');np.add_argument('--hospital',help='HIRA ykiho from hospitals');np.add_argument('--region');np.add_argument('--city');np.add_argument('--name');np.add_argument('--rows',type=int,default=20)
    recipe = subs.add_parser('recipes'); recipe.add_argument('keyword'); recipe.add_argument('--live', action='store_true', help='use live FoodSafety API instead of snapshot')
    subs.add_parser('tour').add_argument('keyword')
    festivals = subs.add_parser('festivals'); festivals.add_argument('--region'); festivals.add_argument('--city'); festivals.add_argument('--from', dest='begin'); festivals.add_argument('--to', dest='end')
    subs.add_parser('dur').add_argument('name', help='DUR ingredient name')
    subs.add_parser('ev-chargers').add_argument('--area', required=True, help='시도 약칭 또는 2자리 행정구역코드')
    mp=subs.add_parser('market-prices');mp.add_argument('item');mp.add_argument('--region', help='KAMIS 지역명 또는 지역코드')
    recall = subs.add_parser('food-recalls'); recall.add_argument('--overseas', action='store_true'); recall.add_argument('--live', action='store_true', help='force API without snapshot fallback')
    health = subs.add_parser('supplements'); health.add_argument('name'); health.add_argument('--live', action='store_true')
    mv=subs.add_parser('movies');period=mv.add_mutually_exclusive_group();period.add_argument('--date',help='YYYYMMDD');period.add_argument('--weekly',action='store_true')
    subs.add_parser('movie-info').add_argument('name')
    gg_sub = subs.add_parser('gg').add_subparsers(dest='action', required=True)
    ge = gg_sub.add_parser('events'); ge.add_argument('keyword', nargs='?'); ge.add_argument('--city'); ge.add_argument('--from', dest='begin'); ge.add_argument('--to', dest='end'); ge.add_argument('--free', action='store_true')
    gp = gg_sub.add_parser('parking'); gp.add_argument('--city', required=True); gp.add_argument('--name')
    seoul_sub = subs.add_parser('seoul').add_subparsers(dest='action', required=True)
    seoul_sub.add_parser('place').add_argument('name')
    reserve = seoul_sub.add_parser('reserve'); reserve.add_argument('keyword', nargs='?'); reserve.add_argument('--kind', choices=['체육','문화','교육']); reserve.add_argument('--open', action='store_true')
    events = seoul_sub.add_parser('events'); events.add_argument('keyword', nargs='?'); event_date = events.add_mutually_exclusive_group(); event_date.add_argument('--date'); event_date.add_argument('--weekend', action='store_true'); events.add_argument('--kind', choices=['공연','전시','교육','축제']); events.add_argument('--gu'); events.add_argument('--free', action='store_true')
    parking = seoul_sub.add_parser('parking'); parking_filter = parking.add_mutually_exclusive_group(); parking_filter.add_argument('name', nargs='?'); parking_filter.add_argument('--gu')
    subway=subs.add_parser('subway').add_subparsers(dest='action',required=True)
    sa=subway.add_parser('arrival');sa.add_argument('station');sa.add_argument('--line')
    subway.add_parser('position').add_argument('line')
    timetable = subway.add_parser('timetable'); timetable.add_argument('station'); timetable.add_argument('--line'); timetable.add_argument('--day', choices=['weekday','saturday','holiday'], default='weekday'); timetable.add_argument('--dir', dest='direction', choices=['up','down']); timetable.add_argument('--after'); timetable.add_argument('--last', action='store_true')
    cat=subs.add_parser('catalog-search');cat.add_argument('query');cat.add_argument('--field',choices=['title','org_nm','category_nm','keywords'],default='title');cat.add_argument('--type',dest='api_type',choices=['REST','LINK']);cat.add_argument('--rows',type=int,default=10)
    ex=subs.add_parser('export10');ex.add_argument('--from',dest='begin',required=True);ex.add_argument('--to',dest='end',required=True)
    drug=subs.add_parser('drug');drug.add_argument('name')
    ben=subs.add_parser('benefits');ben.add_argument('query')
    bz=subs.add_parser('bizinfo');bz.add_argument('keyword',nargs='?');bz.add_argument('--field',help='분야명 일부 (예: 창업, 수출)');bz.add_argument('--region',help='관할·지역명 일부 (예: 경기, 서울)');bz.add_argument('--deadline',help='YYYY-MM-DD; 접수마감이 이 날짜 이후인 공고만');bz.add_argument('--hashtag',help='해시태그 1개 (서버 필터)');bz.add_argument('--rows',type=int,default=10)
    rates=subs.add_parser('sanjae-rates');rates.add_argument('--query','--industry',dest='query');rates.add_argument('--year')
    apt=subs.add_parser('apt-trades');apt.add_argument('--region',required=True);apt.add_argument('--month',required=True);apt.add_argument('--detail',action='store_true');apt.add_argument('--name')
    for command in ('apt-rents','apt-presale-trades'):
        child=subs.add_parser(command);child.add_argument('region');child.add_argument('month');child.add_argument('--name')
    ac=subs.add_parser('apt-complex');ac.add_argument('query');ac.add_argument('--sigungu')
    costs=subs.add_parser('apt-costs');costs.add_argument('kapt_code');costs.add_argument('month')
    aq=subs.add_parser('air');aq.add_argument('sido');aq.add_argument('--station')
    wa=subs.add_parser('weather-alerts');wa.add_argument('--stn')
    for command in ('procurement-awards', 'procurement-bids'):
        proc = subs.add_parser(command)
        proc.add_argument('--kind', choices=PROCUREMENT_KINDS, required=True)
        proc.add_argument('--from', dest='begin', required=True, help='YYYY-MM-DD (KST)')
        proc.add_argument('--to', dest='end', required=True, help='YYYY-MM-DD (KST); up to 7 days inclusive')
        proc.add_argument('--keyword', help='partial bid notice title')
        proc.add_argument('--rows', type=int, default=20)
        proc.add_argument('--page', type=int, default=1)
    subs.add_parser('travel-warning').add_argument('country', help='Korean country name or ISO alpha-2 code')
    w=subs.add_parser('weather');w.add_argument('place',nargs='?');w.add_argument('--days',type=int);location=w.add_mutually_exclusive_group();location.add_argument('--lat',type=float);location.add_argument('--nx',type=int);w.add_argument('--lon',type=float);w.add_argument('--ny',type=int);special=w.add_mutually_exclusive_group();special.add_argument('--travel');special.add_argument('--beach')
    ah=subs.add_parser('applyhome');ah.add_argument('--from',dest='begin');ah.add_argument('--to',dest='end');ah.add_argument('--region')
    cs=subs.add_parser('cosmetics');cs.add_argument('name');cs.add_argument('--ingredients', action='store_true')
    subs.add_parser('food').add_argument('name')
    call = subs.add_parser('call'); call.add_argument('group'); call.add_argument('operation'); call.add_argument('--param', action='append', default=[]); call.add_argument('--rows', type=int); call.add_argument('--page', type=int)
    biz=subs.add_parser('biz-status'); biz.add_argument('--bno',required=True)
    holiday=subs.add_parser('holidays'); holiday.add_argument('--year',required=True); holiday.add_argument('--month')
    for command in ('stock','index','company','financials'):
        p = subs.add_parser(command); p.add_argument('--rows',type=int,default=10); p.add_argument('--page',type=int,default=1)
        if command == 'stock':
            stock = p.add_mutually_exclusive_group(required=True)
            stock.add_argument('--code', help='six-digit issue code, including leading zeros')
            stock.add_argument('--name', help='exact listed issue name (itmsNm)')
            p.add_argument('--date', help='Korean calendar day YYYYMMDD; omitted means latest published close')
        if command == 'index': p.add_argument('--name',required=True); p.add_argument('--date')
        if command == 'company':
            g=p.add_mutually_exclusive_group(required=True); g.add_argument('--name'); g.add_argument('--crno')
        if command == 'financials': p.add_argument('--crno',required=True); p.add_argument('--year')
    dart = subs.add_parser('dart').add_subparsers(dest='action',required=True)
    for action in ('list','company','financials','dividends','shareholders'):
        p=dart.add_parser(action); p.add_argument('--corp-code'); p.add_argument('--name'); p.add_argument('--year'); p.add_argument('--report-code',default='11011'); p.add_argument('--start'); p.add_argument('--end'); p.add_argument('--rows',type=int,default=10); p.add_argument('--page',type=int,default=1)
    krx=subs.add_parser('krx').add_subparsers(dest='action',required=True); p=krx.add_parser('daily'); p.add_argument('--market',choices=['stk','ksq','knx'],required=True); p.add_argument('--date',required=True)
    for family in (dart, krx):
        generic=family.add_parser('call');generic.add_argument('endpoint');generic.add_argument('--param',action='append',default=[]);generic.add_argument('--output',help='save archive responses to this file')
    return parser


def main():
    a = build_parser().parse_args()
    context(command=a.command + (' '+a.action if hasattr(a,'action') else ''))
    if a.command == 'gg':
        import gg
        return gg.dispatch(a)
    if a.command == 'seoul':
        import seoul
        return seoul.dispatch(a)
    if a.command == 'subway':
        if a.action == 'timetable':
            import subway_timetable
            return subway_timetable.timetable(a)
        import seoul_subway
        return (seoul_subway.arrival if a.action == 'arrival' else seoul_subway.position)(a)
    if a.command in ('food-recalls','supplements'):
        import foodsafety
        return (foodsafety.recalls if a.command == 'food-recalls' else foodsafety.supplements)(a)
    if a.command in ('movies','movie-info'):
        import kobis
        return (kobis.movies if a.command == 'movies' else kobis.movie_info)(a)
    if a.command == 'festivals':
        import public_lookups
        return public_lookups.festivals(a)
    if a.command in ('exams','bus-stations','bus-routes','bus-arrival','hospitals','nonpay-fees','recipes','dur','ev-chargers','tour','market-prices'):
        import public_lookups as lookups
        fn={'exams':lookups.exams,'bus-stations':lookups.bus_lookup,'bus-routes':lookups.bus_lookup,'bus-arrival':lookups.bus_arrival,'hospitals':lookups.hospitals,'nonpay-fees':lookups.nonpay,'recipes':lookups.recipes,'dur':lookups.dur,'ev-chargers':lookups.ev_chargers,'tour':lookups.tour,'market-prices':lookups.market_prices}[a.command]
        return fn(a)
    if a.command == 'nps':
        from company_profile import nps
        return nps(a)
    if a.command == 'company-profile':
        from company_profile import build
        return build(a)
    if a.command == 'ops':
        record=next((r for r in datasets() if r['group']==a.group),None)
        if record is None: raise APIError('not_found','등록되지 않은 그룹: '+a.group)
        return {'group':a.group,'operations':record['operations']}
    if a.command in ('dart','krx') and a.action == 'call':
        return registry_call(a.command,a.endpoint,a.param,a.output)
    if a.command == 'apt-complex': return apt_complex(a)
    if a.command == 'apt-costs': return apt_costs(a)
    if a.command == 'air': return air(a)
    if a.command == 'weather-alerts': return weather_alerts(a)
    if a.command in ('procurement-awards', 'procurement-bids'): return procurement(a)
    if a.command == 'travel-warning': return travel_warning(a)
    if a.command == 'weather': return weather(a)
    if a.command in ('catalog-search','export10','drug','benefits','bizinfo','sanjae-rates','apt-trades','apt-rents','apt-presale-trades','applyhome','cosmetics','food'):
        return named_public(a)
    if a.command == 'datasets':
        result=[]
        for row in datasets():
            prefix='DATA_GO_KR_'+row['group']+'_'; result.append({**row, 'format':env(prefix+'FORMAT') or row.get('format'), 'license':env(prefix+'LICENSE') or row.get('license'), 'expiry':env(prefix+'EXPIRES_AT') or row.get('expiry')})
    elif a.command == 'call':
        record=next((row for row in datasets() if row['group']==a.group), None)
        if record is None: raise APIError('not_found','등록되지 않은 그룹: '+a.group)
        operation=next((o for o in record['operations'] if isinstance(o,dict) and o['name']==a.operation),None)
        if operation is None:
            # Retain the original pass-through for newly discovered operations.
            # Required-field validation is available for registered schemas.
            operation={'name':a.operation,'params':[],
                       'sample':record.get('example_params',{}) if a.operation in record['operations'] else {}}
        supplied=param_pairs(a.param) if a.param else None
        automatic={'serviceKey':True,'ServiceKey':True,'numOfRows':a.rows if a.rows is not None else 10,'pageNo':a.page if a.page is not None else 1,
                   'page':a.page if a.page is not None else 1,'perPage':a.rows if a.rows is not None else 10,'resultType':'json','_type':'json',
                   'dataType':'JSON','returnType':'JSON'}
        if a.group == 'TOUR_KOR': automatic.update(MobileOS='ETC', MobileApp='hanapi', _type='json')
        if a.group in ('WEATHER_MID','WEATHER_TOUR','WEATHER_BEACH'):
            import weather_extras
            automatic.update(weather_extras.defaults(a.group,a.operation))
        params=operation_params(operation,supplied,automatic)
        if not a.param and a.group == 'WEATHER_SHORT':
            params.update(weather_base(a.operation))
        rows = a.rows if a.rows is not None else params.get('numOfRows', params.get('perPage', 10))
        page = a.page if a.page is not None else params.get('pageNo', params.get('page', 1))
        for key in ('serviceKey','ServiceKey','numOfRows','pageNo','page','perPage'):
            params.pop(key,None)
        if isinstance(params.get('body'),dict) and 'b_no' in params['body']:
            params['b_no']=','.join(params.pop('body').get('b_no',[]))
        result=data_call(a.group,a.operation,params,rows,page)
    elif a.command == 'biz-status': result=data_call('NTS_BUSINESS_STATUS','status',{'b_no':a.bno},10,1)
    elif a.command == 'holidays':
        if not re.fullmatch(r'\d{4}',a.year) or (a.month and not re.fullmatch(r'0?[1-9]|1[0-2]',a.month)): raise APIError('invalid_params','--year는 2027처럼 네 자리, --month는 1~12로 적어 주세요.')
        params={'solYear':a.year}; params.update({'solMonth':a.month.zfill(2)} if a.month else {})
        result=data_call('SPECIAL_DAYS','getRestDeInfo',params,100,1)
    elif a.command in ('stock','index','company','financials'):
        params={}
        if a.command == 'stock':
            group,op='FSC_STOCK_PRICE','getStockPriceInfo_V2'
            if a.code is not None:
                if not re.fullmatch(r'\d{6}', a.code): raise ValueError('stock code must be six digits')
                params = {'likeSrtnCd': a.code}
            elif a.name.strip():
                params = {'itmsNm': a.name.strip()}
            else:
                raise ValueError('missing issue name')
            params.update({'basDt':a.date} if a.date else {'beginBasDt':(dt.datetime.now(KST).date()-dt.timedelta(days=14)).strftime('%Y%m%d')})
        elif a.command == 'index': group,op='FSC_MARKET_INDEX','getStockMarketIndex_V2'; params={'idxNm':a.name}; params.update({'basDt':a.date} if a.date else {})
        elif a.command == 'company': group,op='FSC_COMPANY_BASIC','getCorpOutline_V2'; params={'crno':a.crno} if a.crno else {'corpNm':a.name}
        else: group,op='FSC_FINANCIAL_STATEMENTS','getSummFinaStat_V2'; params={'crno':a.crno}; params.update({'bizYear':a.year} if a.year else {})
        result=data_call(group,op,params,1000 if a.command == 'stock' else a.rows,a.page)
        if a.command == 'stock':
            records = [r for r in result['items'] if
                       (str(r.get('srtnCd','')).removeprefix('A') == a.code if a.code else r.get('itmsNm') == params['itmsNm'])
                       and (not a.date or str(r.get('basDt')) == a.date)]
            latest = max((str(r.get('basDt','')) for r in records), default=None)
            result.update(items=[r for r in records if r.get('basDt') == latest], latest_available_date=latest)
            result['latest_close'] = [{'code':r.get('srtnCd'), 'name':r.get('itmsNm'), 'date':r.get('basDt'), 'close':r.get('clpr')} for r in result['items']]
    elif a.command == 'dart':
        paths={'list':'list.json','company':'company.json','financials':'fnlttSinglAcnt.json','dividends':'alotMatter.json','shareholders':'hyslrSttus.json'}
        context(source=DART, action='https://opendart.fss.or.kr/')
        params={'crtfc_key':need('OPEN_DART_API_KEY')}
        if a.action != 'list' or a.name or a.corp_code: params['corp_code']=dart_corp(a.name,a.corp_code)
        if a.action in ('financials','dividends','shareholders'):
            if not a.year:
                today=dt.datetime.now(KST).date();a.year=str(today.year-(1 if today.month >= 4 else 2))
            if not re.fullmatch(r'\d{4}',a.year):
                raise APIError('http_error','--year는 사업연도 YYYY 형식이어야 합니다.','krdata.py dart '+a.action+' --year YYYY')
            params.update(bsns_year=a.year,reprt_code=a.report_code)
        if a.action == 'list':
            params.update(page_no=a.page,page_count=a.rows)
            if a.start: params['bgn_de']=a.start
            if a.end: params['end_de']=a.end
        result=decode(request(DART+paths[a.action],params))
        if result.get('status') not in ('000','013'):
            raise APIError('auth_error' if result.get('status') in ('010','011','012','901') else 'http_error', provider_message(result.get('status'),result.get('message')), resultCode=result.get('status'))
        if a.action in ('financials','dividends','shareholders'):
            result.update(business_year=a.year,report_code=a.report_code)
    elif a.command == 'krx':
        return krx_daily(a.market, a.date)
    return result

if __name__ == '__main__':
    sys.exit(run('krdata', main))
