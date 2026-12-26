"""Offline JSON Schemas from the same argparse definitions that execute each example."""
import argparse
from datetime import datetime
from functools import lru_cache
import importlib
import json
from pathlib import Path
import shlex

from _common import operation_registry

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = 'https://json-schema.org/draft/2020-12/schema'


@lru_cache(maxsize=None)
def parser_for(script):
    return importlib.import_module(Path(script).stem).build_parser()


def arguments(command):
    script, *tokens = shlex.split(command)
    if script == 'scripts/apd.py' and tokens[:1] == ['law']:
        verb = tokens[1]
        schema = json.loads((ROOT / 'specs/law-arguments.json').read_text())[verb]
        if verb == 'law':
            schema['properties']['--date']['default'] = datetime.now().strftime('%Y%m%d')
        return [script, 'law', verb], schema
    parser = parser_for(script)
    prefix = [script]
    while True:
        sub = next((a for a in parser._actions if isinstance(a, argparse._SubParsersAction)), None)
        if not sub:
            break
        name = tokens.pop(0)
        prefix.append(name)
        parser = sub.choices[name]

    properties, required, positional = {}, [], []
    for action in parser._actions:
        if action.dest == 'help':
            continue
        name = action.option_strings[0] if action.option_strings else action.dest
        kind = 'boolean' if action.nargs == 0 else {int: 'integer', float: 'number'}.get(action.type, 'string')
        spec = {'type': kind}
        if action.choices is not None:
            spec['enum'] = list(action.choices)
        if action.option_strings:
            if len(action.option_strings) > 1:
                spec['x-aliases'] = action.option_strings[1:]
        else:
            positional.append(name)
            if tokens and not tokens[0].startswith(('{', '[', '(', '-')):
                spec['const'] = tokens.pop(0)
        if isinstance(action, argparse._AppendAction):
            spec = {'type': 'array', 'items': spec}
        if action.default is not None and action.default != argparse.SUPPRESS:
            spec['default'] = action.default
        if name == '--limit':
            spec['minimum'] = 1
        if action.required:
            required.append(name)
        properties[name] = spec

    schema = {'$schema': SCHEMA, 'type': 'object', 'properties': properties,
              'required': required, 'additionalProperties': False, 'x-positionals': positional}
    for group in parser._mutually_exclusive_groups:
        options = [{'required': [a.option_strings[0] if a.option_strings else a.dest]} for a in group._group_actions]
        if not group.required:
            options = [*options, {'not': {'anyOf': options}}]
        schema.setdefault('allOf', []).append({'oneOf': options})
    return prefix, schema


# Top-level data returned by each command. Row shapes of generic operations are open:
# data.go.kr, DART, KIPRIS, etc. return different columns per operation and date.
RESULTS = {
    'law.law': 'status target title id master_id as_of effective_date promulgation_date link articles',
    'law.history': 'status id results',
    'law.search': 'status target targets query total_count results by_target target_errors detail detail_error guide format response html',
    'law.case': 'status target id title date case_number question answer link content response html',
    'krdata.datasets': 'items',
    'krdata.ops': 'group operations',
    'krdata.company-profile': 'as_of identity sections complete',
    'krdata.nps': 'identity query latest_month series complete sources',
    'krdata.exams': 'year years sections complete',
    'krdata.bus-arrival': 'stations sources route_errors selection_required fetched_at',
    'krdata.dur': 'query sections complete',
    'krdata.cosmetics': 'query items sections complete',
    'krdata.recipes': 'query mushrooms grains mafra foodsafety complete',
    'krdata.bizinfo': 'items totalCount matched returned scanned filters pages_fetched',
    'krdata.market-prices': 'items matched query availability requested_date survey_dates',
    'krdata.food-recalls': 'items service retrieval totalCount returned resultCode',
    'krdata.supplements': 'query recognition individual nutrition retrieval complete',
    'krdata.movies': 'request boxofficeType showRange dailyBoxOfficeList weeklyBoxOfficeList',
    'krdata.movie-info': 'query selected candidates movieInfo selection_required',
    'krdata.apt-costs': 'kaptCode month costs sum available_sum complete unit',
    'krdata.apt-trades': 'summary items totalCount returned',
    'krdata.apt-rents': 'summary items totalCount returned',
    'krdata.apt-complex': 'items matched searched closest_candidates',
    'krdata.applyhome': 'items matchCount scanned pages search_complete filters',
    'krdata.air': 'items totalCount today_forecast matched units grade_fields',
    'krdata.weather': 'place daily days_ahead grid observations forecast short_range mid_land mid_temperature complete',
    'krdata.weather.current': 'grid coordinates timezone observations forecast category_units',
    'krdata.weather.travel': 'selected alternatives forecast',
    'krdata.weather.beach': 'selected sections complete',
    'krdata.stock': 'items totalCount latest_available_date latest_close resultCode',
    'krdata.sanjae-rates': 'items totalCount rate_unit selected_year matched',
    'krdata.dart.company': 'status message corp_code corp_name stock_code bizr_no jurir_no',
    'krdata.dart.call': 'endpoint status message list files format',
    'krdata.krx.daily': 'OutBlock_1 totalCount pages provider notice',
    'krdata.krx.call': 'endpoint OutBlock_1',
    'krdata.subway.timetable': 'station_query day groups direction_filter',
    'krdata.subway.arrival': 'items totalCount returned matched request line_filter',
    'krdata.subway.position': 'items totalCount returned request',
    'krdata.seoul.place': 'place crowding weather road_summary nearby_parking',
    'krdata.travel-warning': 'country_query warnings fetched_at',
    'krdata.procurement.awards': 'items totalCount truncated has_next_page excluded_date_rows',
    'krdata.procurement.bids': 'items totalCount truncated has_next_page excluded_date_rows',
    'kosis.list': 'items',
    'kosis.search': 'items',
    'kosis.meta': 'orgId tblId dimensions items',
    'kosis.data': 'items selected',
    'kipris.detail': 'resultCode item bibliography',
    'kipris.call': 'product operation resultCode response',
    'kobis.call': 'boxofficeType showRange dailyBoxOfficeList weeklyBoxOfficeList movieList movieInfo',
    'foodsafety.health': 'query recognition individual nutrition retrieval complete',
    'gg.info': 'service provenance',
    'gg.search': 'query category totalCount returned items provenance',
    'gg.call': 'items service resultCode availability returned totalCount search_complete',
    'gg.facilities': 'items matched returned truncated complete sources filters',
    'ecos.key-stats': 'data query matched scanned search_complete',
    'ecos.search': 'data latest_available_period',
    'finra.token-check': 'token_type expires_in cache_hit',
    'finra.query': 'items count sort partitions limit scope',
    'finra.ats': 'items count sort partitions limit scope',
    'finra.short-volume': 'date symbol count items',
    'nps.pension': 'person basis record scenarios notes',
    'kev.search': 'items retrieval catalogVersion dateReleased total matched',
    'its.road-events': 'items matched returned scanned cached bbox filters fetched_at',
}
ARRAYS = set('items survey_dates closest_candidates operations articles results stations route_errors series costs daily alternatives latest_close list files OutBlock_1 groups weather nearby_parking warnings dimensions partitions scenarios notes candidates movieList dailyBoxOfficeList weeklyBoxOfficeList'.split())
OBJECTS = set('identity observations grid coordinates units category_units grade_fields today_forecast crowding road_summary summary record years bbox filters rate_unit item bibliography'.split())
INTEGERS = set('count pages returned scanned matched total expires_in limit days_ahead total_count'.split())
BOOLEANS = set('ok search_complete complete cached cache_hit selection_required has_next_page'.split())


def output(ident):
    defaults = ('data' if ident.startswith('ecos.') else
                'status message list' if ident.startswith('krdata.dart.') else
                'items totalCount returned retrieval' if ident.startswith('foodsafety.') else
                'items totalCount resultCode')
    properties = {'ok': {'type': 'boolean'}, 'module': {'type': 'string'}, 'command': {'type': 'string'},
                  'source': {'type': ['string', 'null']}, 'credential': {'type': 'string'}, 'license': {},
                  'error': {'type': ['null', 'object'], 'properties': {
                      k: {'type': ['string', 'null']} for k in ('code', 'message', 'action', 'url', 'key', 'keyless_alternative')}}}
    for name in RESULTS.get(ident, defaults).split():
        kind = ('array' if name in ARRAYS else 'object' if name in OBJECTS else
                'integer' if name in INTEGERS else 'boolean' if name in BOOLEANS else None)
        properties[name] = {'type': [kind, 'null']} if kind else {}
    if ident == 'krdata.krx.daily':
        properties['totalCount'] = {'type': 'integer'}
        properties['provider'] = {'const': 'FSC_STOCK_PRICE'}
        from krdata import DAILY_FIELDS
        properties['OutBlock_1']['items'] = {'type': 'object', 'properties': {
            field: {'type': ['string', 'null']} for field in (*DAILY_FIELDS, 'SECT_TP_NM')}}
    if ident == 'krdata.stock':
        properties['latest_close']['items'] = {'type': 'object', 'properties': {
            field: {'type': ['string', 'null']} for field in ('code', 'name', 'date', 'close')}}
    return {'$schema': SCHEMA, 'type': 'object', 'required': ['ok', 'error'], 'properties': properties}


@lru_cache(maxsize=1)
def datasets():
    return {x['group']: x for x in json.loads((ROOT / 'catalog.json').read_text(encoding='utf-8'))}


def export(row):
    ident = row['id']
    prefix, args = arguments(row['command'])
    result = {k: row[k] for k in ('id', 'category', 'title_ko', 'command', 'example', 'keys', 'quota',
                                   'status', 'datasets', 'limits_ko')}
    catalog = datasets()
    limits = {group: catalog[group]['dev_daily_limit'] for group in row['datasets']
              if catalog.get(group, {}).get('dev_daily_limit')}
    if limits:
        result['quota'] = {**(row['quota'] or {}), 'dev_daily_by_dataset': limits}
    if ident == 'nps.pension':
        # No local personal record is needed to run the exported example.
        result['example'] = 'scripts/nps_pension.py estimate --birth 1990-01 --paid-months 120 --avg-income 3000000'
    result.update(argv_prefix=prefix, args=args, output_schema=output(ident))
    if ident == 'krdata.krx.call':
        routes = {}
        for entry in operation_registry('krx')['endpoints']:
            route = entry['fsc']
            dataset = catalog[route['group']]
            routes[entry['id']] = {**route, 'url': dataset.get('source') or dataset['operation_sources'][0]}
        result['fsc_replacements'] = routes
    return result
