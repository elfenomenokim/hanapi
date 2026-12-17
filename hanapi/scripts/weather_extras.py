"""KMA place codes, medium-range forecasts and travel/beach weather."""
import datetime as dt
import json
from pathlib import Path
import re
from types import SimpleNamespace
import _common
from _common import APIError
from krdata import data_call, weather_base, weather
from public_lookups import call, section

KST = dt.timezone(dt.timedelta(hours=9))


def codes():
    return json.loads((Path(__file__).resolve().parent.parent / 'specs/weather_places.json').read_text())


def defaults(group, operation):
    now = dt.datetime.now(KST)
    if group == 'WEATHER_MID':
        published = now - dt.timedelta(minutes=10)
        if published.hour < 6: published -= dt.timedelta(days=1)
        hour = 18 if published.hour >= 18 else 6
        return {'tmFc': published.strftime('%Y%m%d') + f'{hour:02d}00', 'dataType': 'JSON'}
    if group == 'WEATHER_TOUR':
        return {'CURRENT_DATE': (now - dt.timedelta(hours=1)).strftime('%Y%m%d%H'), 'dataType': 'JSON'}
    if group == 'WEATHER_BEACH':
        values = {'dataType': 'JSON'}
        if operation in ('getUltraSrtFcstBeach', 'getVilageFcstBeach'):
            values.update(weather_base('getUltraSrtFcst' if operation == 'getUltraSrtFcstBeach' else 'getVilageFcst', now))
        elif operation in ('getWhBuoyBeach', 'getTwBuoyBeach'):
            values['searchTime'] = (now - dt.timedelta(hours=1)).strftime('%Y%m%d%H00')
        else: values['Base_date' if operation == 'getSunInfoBeach' else 'base_date'] = now.strftime('%Y%m%d')
        return values
    return {}


def compact(value):
    return re.sub(r'\s+', '', value)


def choose(records, query, field='name'):
    exact = [r for r in records if compact(r[field]) == compact(query)]
    found = exact or [r for r in records if compact(query) in compact(r[field])]
    names = {r[field] for r in found}
    if len(names) != 1:
        raise APIError('selection_required', '지명을 더 정확히 지정하세요.', candidates=found)
    return found[0], found


def place(name):
    data = codes(); query = compact(name)
    grids = []
    for r in data['grids']:
        aliases = {compact(r['name']), compact(r['city'])}
        if not r['city']:
            aliases.add(re.sub(r'(특별자치시|특별자치도|특별시|광역시|도)$', '', r['province']))
        # "서울 강남구" is the natural way to name a district: province short name + city.
        if r['city']:
            aliases.add(re.sub(r'(특별자치시|특별자치도|특별시|광역시|도)$', '', r['province']) + compact(r['city']))
        if query in aliases: grids.append(r)
    if not grids: grids = [r for r in data['grids'] if query in compact(r['name'])]
    if len(grids) != 1: raise APIError('selection_required', '시군구를 더 정확히 지정하세요.', candidates=grids)
    grid = grids[0]
    matches = [r for r in data['mid'] if r['type'] == 'C' and compact(r['name']) in compact(grid['name'])]
    if not matches: raise APIError('not_found', '이 지명의 중기기온 코드를 찾지 못했습니다.', selected=grid)
    temperature = max(matches, key=lambda r: len(r['name']))
    lands = [r for r in data['mid'] if r['type'] == 'A' and temperature['code'].startswith(r['code'].rstrip('0'))]
    if not lands: raise APIError('not_found', '이 지명의 중기육상 코드를 찾지 못했습니다.', selected=grid)
    return {**grid, 'temperature_region': temperature, 'land_region': max(lands, key=lambda r: len(r['code'].rstrip('0')))}


def complete_section(group, operation, params):
    result = section(group, operation, params, 1000)
    if not result['ok']: return result
    rows = list(result['items']); total = int(result['totalCount'] or 0); page = 1
    while len(rows) < total:
        page += 1
        try:
            more = data_call(group, operation, params, 1000, page)
        except APIError as exc:
            result.update(ok=False, error=exc.error())
            break
        if not more['items']: break
        rows.extend(more['items'])
    complete = len(rows) >= total
    if not complete and result['ok']:
        result.update(ok=False, error={'code':'incomplete', 'message':'예보 페이지를 모두 받지 못했습니다.'})
    return {**result, 'items':rows, 'returned':len(rows), 'pages':page, 'search_complete':complete}


def daily_summary(rows, tour=False):
    grouped = {}
    for row in rows:
        date = str(row.get('tm') or '')[:10] if tour else str(row.get('fcstDate') or '')
        if re.fullmatch(r'\d{8}', date): date = f'{date[:4]}-{date[4:6]}-{date[6:]}'
        if not date: continue
        day = grouped.setdefault(date, {})
        time = str(row.get('tm') or '')[11:16] if tour else str(row.get('fcstTime') or '')
        if time: day.setdefault('_times',set()).add(time)
        if tour:
            values = {'TMP':row.get('th3'), 'POP':row.get('pop'), 'SKY':row.get('sky')}
        else:
            values = {row.get('category'):row.get('fcstValue')}
        for category, value in values.items():
            if value is not None and str(value).strip() not in ('', '-', ':'):
                day.setdefault(category, set()).add(str(value))
    summaries = []
    for date, values in sorted(grouped.items()):
        def numbers(*categories):
            return [float(v) for c in categories for v in values.get(c, []) if re.fullmatch(r'-?\d+(?:\.\d+)?',v)]
        temperatures = numbers('TMP','T1H')
        lows = numbers('TMN') or temperatures; highs = numbers('TMX') or temperatures
        rain = numbers('POP')
        times = sorted(values.get('_times',[]))
        summaries.append({'date':date, 'time_coverage':{'from':times[0], 'to':times[-1], 'forecast_times':len(times)} if times else None,
                          'temperature_min_c':min(lows) if lows else None,
                          'temperature_max_c':max(highs) if highs else None,
                          'temperature_basis':'TMN/TMX when available; otherwise forecast sample range',
                          'rain_probability_max_pct':max(rain) if rain else None,
                          'rain_amount_hourly_mm':sorted(values.get('PCP',set()) | values.get('RN1',set())),
                          'sky_codes':sorted(values.get('SKY',[])),
                          'precipitation_type_codes':sorted(values.get('PTY',[]))})
    return summaries


def forecast_output(result, tour=False):
    output = {k:v for k,v in result.items() if k != 'items'}
    output['daily'] = daily_summary(result.get('items',[]), tour)
    if _common.output_all(): output['items'] = result.get('items',[])
    return output


def forecast(args):
    if not args.place: raise APIError('missing_params', '--days에는 지명이 필요합니다.', 'weather 서울 --days 7')
    days = args.days or 3
    if not 1 <= days <= 10: raise APIError('invalid_params', '--days는1~10입니다.')
    selected = place(args.place)
    current = weather(SimpleNamespace(lat=None, lon=None, nx=selected['nx'], ny=selected['ny'], place=None, days=None, travel=None, beach=None))
    params = {**weather_base('getVilageFcst'), 'nx': selected['nx'], 'ny': selected['ny']}
    short = complete_section('WEATHER_SHORT', 'getVilageFcst', params)
    land = section('WEATHER_MID', 'getMidLandFcst', {'regId': selected['land_region']['code']}, 10)
    temperature = section('WEATHER_MID', 'getMidTa', {'regId': selected['temperature_region']['code']}, 10)
    summaries = {r['date']:r for r in daily_summary(short.get('items',[]))}
    today = dt.datetime.now(KST).date(); daily = []
    for offset in range(1, days + 1):
        date = today + dt.timedelta(days=offset)
        def medium(result):
            values = [{k: v for k, v in r.items() if re.search(r'(?:wf|rnSt|taMin|taMax)' + str(offset) + r'(?:Am|Pm|Low|High)?$', k, re.I)} for r in result.get('items', [])]
            return [r for r in values if r]
        day = {'date':date.isoformat(), 'days_ahead':offset,
               'short_summary':summaries.get(date.isoformat()),
               'mid_land':medium(land), 'mid_temperature':medium(temperature)}
        if _common.output_all(): day['short'] = [r for r in short.get('items',[]) if r.get('fcstDate') == date.strftime('%Y%m%d')]
        daily.append(day)
    if not _common.output_all():
        observations = current['observations']
        current['observations'] = {k:v for k,v in observations.items() if k != 'items'}
        current['observations']['values'] = {r['category']:r.get('obsrValue') for r in observations['items']}
        current['forecast'] = forecast_output(current['forecast'])
    return {**current, 'place': selected, 'days_ahead': days, 'daily': daily,
            'short_range':forecast_output(short), 'mid_land':land, 'mid_temperature':temperature,
            'complete':short['ok'] and land['ok'] and temperature['ok'],
            'note':'오늘 관측과 내일부터N일 후까지의 일별 요약입니다. 강수량은 시간별 원문 범주이며 합계가 아닙니다. SKY/PTY는 제공기관 코드이며 중기예보 발표시각·구역은 별도입니다. --all은 예보 원문도 표시하며 빈 날짜는 추정하지 않습니다.'}


def travel(name):
    selected, alternatives = choose(codes()['spots'], name)
    forecast = complete_section('WEATHER_TOUR', 'getTourStnVilageFcst1', {'COURSE_ID': selected['course_id'], 'HOUR': '24'})
    if forecast['ok']:
        forecast['items'] = [r for r in forecast['items'] if str(r.get('spotAreaId')) == selected['spot_id']]
        forecast['matched'] = len(forecast['items'])
    return {'selected': selected, 'alternatives': alternatives, 'forecast':forecast_output(forecast, tour=True),
            'complete': forecast['ok'], 'note': '같은 관광지의 여러 코스 중 첫 공식 코드를 사용하며 대체 코드를 함께 표시합니다. 관광지 예보만 조회하며 시군구 기후지수는 별도 등록 작업입니다.'}


def beach(name):
    data = codes()['beaches']
    query = compact(name).replace('해수욕장', '').replace('해변', '')
    matches = [r for r in data if compact(r['name']).replace('해수욕장', '').replace('해변', '') == query]
    selected, alternatives = choose(matches or data, name if not matches else matches[0]['name'])
    operations = ('getUltraSrtFcstBeach', 'getVilageFcstBeach', 'getWhBuoyBeach', 'getTwBuoyBeach', 'getTideInfoBeach', 'getSunInfoBeach')
    sections = {op:complete_section('WEATHER_BEACH', op, {'beach_num':selected['number']}) for op in operations}
    # The provider sometimes returns successful placeholder rows for unavailable observations.
    for op, fields in [('getSunInfoBeach',('sunrise','sunset')), ('getTideInfoBeach',('tiTime','tiType','tilevel'))]:
        result = sections[op]
        if result['ok']:
            missing = [field for field in fields if not any(re.search(r'\d',str(r.get(field) or '')) if field != 'tiType' else str(r.get(field) or '').strip() not in ('','-',':') for r in result['items'])]
            if missing:
                result.update(ok=False, missing_fields=missing, error={'code':'no_data','message':'제공기관이 빈 값 또는 자리표시자를 반환했습니다.'})
                for row in result['items']:
                    for field in missing: row[field] = None
    for op in operations[:2]: sections[op] = forecast_output(sections[op])
    return {'selected': selected, 'sections': sections, 'complete': all(r['ok'] for r in sections.values()),
            'note':'해수욕장 예보는 일별 요약이며 --all은 원문 예보행도 표시합니다. 관측·조석·일출일몰의 서로 다른 시각을 보존하며 빈 값과 자리표시자는 no_data입니다. 강수량 범주는 시간별 원문이며 합계가 아닙니다.'}
