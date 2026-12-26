"""Find and run Korean public data commands. Discovery never calls a model or an API."""
import argparse
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from getpass import getpass
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
# The providers are also executable standalone scripts. Keep their local imports local.
sys.path.insert(0, str(ROOT / 'scripts'))
import _common as common
import _ranking
import access
import command_schema


@lru_cache(maxsize=1)
def catalog():
    data = json.loads((ROOT / 'commands.json').read_text(encoding='utf-8'))
    return {row['id']: row for row in data['commands']}


def entry(ident):
    if ident not in catalog():
        raise common.APIError('unknown_command', 'Unknown command ID.', 'hanapi commands')
    return catalog()[ident]


def prefix(row):
    tokens, schema = command_schema.arguments(row['command'])
    for name in schema['x-positionals']:
        if 'const' not in schema['properties'][name]:
            break
        tokens.append(schema['properties'][name]['const'])
    return tokens


def detail(row):
    data = command_schema.export(row)
    head = prefix(row)
    public = ['hanapi', 'run', row['id']]
    for k in ('command', 'example'):
        parts = shlex.split(data[k])
        if parts[:len(head)] != head:
            raise ValueError('Inconsistent command registry: ' + row['id'])
        data[k] = shlex.join([*public, *parts[len(head):]])
    data['argv_prefix'] = public
    schema = data['args']
    for name in list(schema['x-positionals']):
        if 'const' in schema['properties'][name]:
            schema['x-positionals'].remove(name)
            del schema['properties'][name]
            if name in schema['required']:
                schema['required'].remove(name)
    return data


def search(question, top=3):
    if not question.strip() or len(question) > 500 or not 1 <= top <= 20:
        raise common.APIError('invalid_params', 'Use 1–500 characters and --top 1–20.')
    entries = list(catalog().values())
    results = []
    for score, ident in _ranking.rank(question, entries):
        row = catalog()[ident]
        if score < 5 and not _ranking.pattern_hit(question, row):
            continue
        data = detail(row)
        results.append({k: data[k] for k in ('id', 'title_ko', 'keys', 'example')})
        if len(results) == top:
            break
    return results


def dated_args(ident, phrase, today):
    """Resolve only explicit, unambiguous day/subject forms. Never fill from a sample."""
    text = re.sub(r'\s*(?:알려\s*줘|보여\s*줘|알려주세요|어때|얼마야|조회)\s*[.!]?$', '', phrase)
    if ident == 'krdata.weather':
        match = re.fullmatch(r'(?:(?:내일\s+)(.+?)|(.+?)\s+내일)\s*(?:날씨|일기예보)', text)
        if match:
            import weather_extras
            name = match[1] or match[2]
            try:
                weather_extras.place(name)
            except common.APIError:
                return None
            return today + timedelta(days=1), [name, '--days', '1']
    if ident == 'krdata.stock':
        match = re.fullmatch(r'(?:(?:어제\s+)(\w+)|(\w+)\s+어제)\s*종가', text)
        if match:
            name = match[1] or match[2]
            day = today - timedelta(days=1)
            flag = '--code' if re.fullmatch(r'[0-9]{6}', name) else '--name'
            return day, [flag, name, '--date', day.strftime('%Y%m%d')]
    return None


def ask(question):
    if not question.strip() or len(question) > 500:
        raise common.APIError('invalid_params', 'Use 1–500 characters.')
    parts = re.split(r'[,;?？]|(?:이?랑|하고|그리고|\s및|(?<=날씨)와|(?<=종가)와)\s+', question)
    matches, unmatched = [], []
    today = datetime.now(timezone(timedelta(hours=9))).date()
    for phrase in filter(None, map(str.strip, parts)):
        choices = search(phrase, 1)
        if not choices:
            unmatched.append(phrase)
            continue
        match = choices[0]
        ident = match['id']
        sources = command_schema.datasets()
        urls = {}
        for group in entry(ident)['datasets']:
            data = sources.get(group, {})
            url = data.get('source') or next(iter(data.get('operation_sources') or []), None)
            if url:
                urls[group] = url
        match['datasets'] = urls
        match['missing_keys'] = [name for name in match['keys'] if not common.env(name)]
        resolved = dated_args(ident, phrase, today)
        if resolved:
            day, args = resolved
            match.pop('example')
            match.update(date_kst=day.isoformat(), args=args, run=shlex.join(['hanapi', 'run', ident, *args]))
        matches.append({'question': phrase, **match})
    return {'matches': matches, 'unmatched': unmatched, 'executed': False}


def run_command(ident, args):
    row = entry(ident)
    script, *fixed = prefix(row)
    # The public distribution never ships third-party food snapshots.
    if 'FOODSAFETY_API_KEY' in row['keys'] and '--live' in row['command'] and '--live' not in args:
        args = ['--live', *args]
    try:
        argv = common.law_argv([*fixed[1:], *args]) if ident.startswith('law.') else [sys.executable, '-I', str(ROOT / script), *fixed, *args]
        result = subprocess.run(argv,
                                capture_output=True, text=True, encoding='utf-8', timeout=90)
    except subprocess.TimeoutExpired:
        raise common.APIError('timeout', 'Provider timed out. Check its status before retrying.') from None
    provider = 'law.py' if ident.startswith('law.') else Path(script).name
    shown_fixed = fixed[1:] if ident.startswith('law.') else fixed
    if any(a in ('-h', '--help') for a in args) and result.returncode == 0:
        return result.stdout.replace(provider + ' ' + ' '.join(shown_fixed), 'hanapi run ' + ident), 0
    try:
        data = json.loads(result.stdout)
        # Provider scripts name themselves in their advice; an installed user only has hanapi.
        error = data.get('error') or {}
        if str(error.get('action')).startswith(provider + ' '):
            error['action'] = 'hanapi run ' + ident + ' --help'
        return data, result.returncode
    except ValueError:
        if '--md' in args and result.stdout.strip():  # the law commands print Markdown on request
            advice = r'· ' + re.escape(provider) + r' .*'
            return re.sub(advice, '· hanapi run ' + ident + ' --help', result.stdout.rstrip('\n')), result.returncode
        raise common.APIError('provider_error', 'Provider returned no JSON.', 'hanapi show ' + ident) from None


class Parser(argparse.ArgumentParser):
    def error(self, message):
        if 'setup' in sys.argv:
            message = 'Use hanapi setup --key NAME'
        super().error(message)


@common.quiet_pipe
def main():
    parser = Parser(prog='hanapi', description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    def command(name, help_text):
        p = sub.add_parser(name, help=help_text)
        p.add_argument('--json', action='store_true', help='JSON output (default)')
        return p

    for name, summary in [('ask', '한국어 질문을 명령으로 연결 · route one or more questions offline'),
                          ('search', 'rank commands by a Korean question')]:
        p = command(name, summary)
        p.add_argument('question')
        if name == 'search':
            p.add_argument('--top', type=int, default=3)
    p = command('commands', 'list command schemas and examples')
    p.add_argument('--fields', help='comma-separated fields, e.g. id,title_ko')
    p.add_argument('--limit', type=int, default=None)
    command('show', 'show one command and argument schema').add_argument('id')
    p = command('run', 'run an ID with its own arguments (run ID --help)')
    p.add_argument('id')
    p.add_argument('args', nargs=argparse.REMAINDER)
    command('keys', 'issuer, signup and approval details')
    command('doctor', 'probe configured providers; missing keys need no network').add_argument('--key', action='append')
    command('setup', 'verify and save a key using a hidden prompt').add_argument('--key', required=True)
    sub.add_parser('mcp', help='start the optional FastMCP server on stdio')
    args = parser.parse_args()
    status = 0
    try:
        if args.action == 'commands':
            if args.limit is not None and args.limit < 1:
                parser.error('--limit must be positive')
            rows = list(catalog().values())[:args.limit]
            result = {'commands': [common.project(detail(row), args.fields) for row in rows]}
        elif args.action == 'show':
            result = detail(entry(args.id))
        elif args.action == 'search':
            result = {'matches': search(args.question, args.top)}
        elif args.action == 'ask':
            result = ask(args.question)
        elif args.action == 'keys':
            result = access.registry()
        elif args.action == 'setup':
            key = args.key.partition('=')[0]
            if key not in access.registry():
                parser.error('Unknown key name')
            assignment = args.key if '=' in args.key else key + '=' + getpass(key + ': ')
            result = access.setup([assignment])
            status = 0 if result['ok'] else 1
        elif args.action == 'doctor':
            result = access.doctor(args.key)
        elif args.action == 'run':
            result, status = run_command(args.id, args.args)
        else:
            try:
                from .server import serve
            except ImportError as exc:
                if exc.name != 'fastmcp':
                    raise
                parser.error('The MCP server needs the optional mcp extra. Install it the way you installed hanapi:\n'
                             "  pipx: pipx install --force 'hanapi[mcp]'\n"
                             "  uv:   uv tool install --force 'hanapi[mcp]'\n"
                             "  pip:  python -m pip install 'hanapi[mcp]'")
            serve()
            return 0
    except common.APIError as exc:
        result, status = {'ok': False, 'error': exc.error()}, 2
    print(result if isinstance(result, str) else json.dumps(result, ensure_ascii=False))
    return status


if __name__ == '__main__':
    sys.exit(main())
