"""Exercise the installed package, not checkout modules. No keys or network required."""
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class PortableCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.env = {'HOME': tmp.name, 'PATH': os.defpath, 'LANG': 'en_US.UTF-8'}

    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, '-I', '-m', 'hanapi.cli', *args], env=self.env,
                                capture_output=True, text=True, cwd=self.home, timeout=20)
        self.assertEqual(result.returncode, code, result.stderr or result.stdout[:400])
        return json.loads(result.stdout)

    def test_split_and_bind_korean_dates_without_credentials(self):
        today = datetime.now(timezone(timedelta(hours=9))).date()
        answer = self.cli('ask', '부산 내일 날씨랑 삼성전자 어제 종가 알려줘')
        self.assertFalse(answer['executed'])
        weather, stock = answer['matches']
        self.assertEqual(weather['args'], ['부산', '--days', '1'])
        self.assertEqual(weather['date_kst'], (today + timedelta(days=1)).isoformat())
        yesterday = (today - timedelta(days=1)).strftime('%Y%m%d')
        self.assertEqual(stock['args'], ['--name', '삼성전자', '--date', yesterday])
        self.assertEqual(set(weather['datasets']), {'WEATHER_SHORT', 'WEATHER_MID'})
        for row in (weather, stock):
            self.assertNotIn('example', row)
            self.assertEqual(row['missing_keys'], ['DATA_GO_KR_SERVICE_KEY'])
            err = self.cli('run', row['id'], *row['args'], code=1)['error']
            self.assertEqual(err['code'], 'missing_key')
            self.assertIn(err['url'], row['datasets'].values())
        second = self.cli('ask', '어제 000660 종가')['matches'][0]
        self.assertEqual(second['args'], ['--code', '000660', '--date', yesterday])

    def test_discovery_and_keyless_data(self):
        self.assertEqual(self.cli('search', '근로기준법 제60조', '--top', '1')['matches'][0]['id'], 'law.law')
        self.assertEqual(self.cli('ask', 'qzxvplm123456')['matches'], [])
        self.assertNotIn('run', self.cli('ask', '날씨 알려줘')['matches'][0])
        self.assertTrue(self.cli('run', 'gg.search', '주차', '--rows', '1')['items'][0]['name'])
        self.assertEqual(self.cli('show', 'foodsafety.recipes')['keys'], ['FOODSAFETY_API_KEY'])
        food = self.cli('run', 'foodsafety.recipes', '두부', '--limit', '1')
        self.assertEqual(food['retrieval'], 'live')
        self.assertFalse(food['complete'])
        self.assertFalse(any((Path(__file__).resolve().parents[1] / 'hanapi').rglob('*.csv.gz')))

    def test_example_schemas_and_dispatch_prefixes(self):
        # Parse every example against its real parser without running the provider.
        check = """
from hanapi import cli
import shlex
for row in cli.catalog().values():
    data = cli.detail(row)
    name, verb, ident, *args = shlex.split(data['example'])
    assert (name, verb, ident) == ('hanapi', 'run', row['id'])
    if ident.startswith('law.'):
        # The installed parser is the native helper, not the workspace's apd.py.
        help_text, status = cli.run_command(ident, [*args, '--help'])
        assert status == 0 and help_text.startswith('usage: hanapi run ' + ident + ' '), ident
    else:
        script, *options = cli.prefix(row)
        cli.command_schema.parser_for(script).parse_args([*options, *args])
    assert set(data['keys']) <= cli.access.registry().keys()
"""
        result = subprocess.run([sys.executable, '-I', '-c', check], cwd=self.home,
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = self.cli('commands', '--fields', 'id,keys')['commands']
        self.assertGreaterEqual(len(data), 100)
        self.assertNotIn('nps.pension', [r['id'] for r in data])
        self.assertFalse(any(r['id'].startswith('finra.') for r in data))
        self.assertEqual(self.cli('run', '../bad.py', code=2)['error']['code'], 'unknown_command')

    def test_a_reader_that_stops_early_gets_no_traceback(self):
        for args in (['--help'], ['commands'], ['keys'], ['search', '날씨'], ['ask', '내일 날씨'], ['show', 'law.law'],
                     ['doctor', '--key', 'DATA_GO_KR_SERVICE_KEY'], ['run', 'gg.search', '주차'],
                     ['run', 'krdata.weather', '--help']):
            with self.subTest(args=args):
                reader, writer = os.pipe()
                os.close(reader)
                try:
                    done = subprocess.run([sys.executable, '-I', '-m', 'hanapi.cli', *args], env=self.env, stdout=writer,
                                          stderr=subprocess.PIPE, text=True, cwd=self.home, timeout=20)
                finally:
                    os.close(writer)
                self.assertEqual((done.stderr, done.returncode), ('', 141))

    def test_advice_names_commands_an_installed_user_has(self):
        for args in (['law.law', '--name', '근로기준법', '--article', '제0조'], ['krdata.weather', '--bogus']):
            error = self.cli('run', *args, code=1)['error']
            self.assertEqual(error['action'], 'hanapi run ' + args[0] + ' --help')

    def test_markdown_output(self):
        # A wrong article is refused before any request, so this needs neither a key nor the network.
        done = subprocess.run([sys.executable, '-I', '-m', 'hanapi.cli', 'run', 'law.law', '--name', '근로기준법',
                               '--article', '제0조', '--md'], env=self.env, capture_output=True, text=True, cwd=self.home, timeout=20)
        self.assertEqual((done.returncode, done.stderr), (1, ''))
        self.assertTrue(done.stdout.startswith('Credential: '), done.stdout)
        self.assertIn('invalid_params: ', done.stdout)
        self.assertIn('· hanapi run law.law --help', done.stdout)

    @unittest.skipIf(importlib.util.find_spec('fastmcp'), 'The mcp extra is installed')
    def test_missing_mcp_extra_names_every_installer(self):
        done = subprocess.run([sys.executable, '-I', '-m', 'hanapi.cli', 'mcp'], env=self.env,
                              capture_output=True, text=True, cwd=self.home, timeout=20)
        self.assertEqual(done.returncode, 2)
        for command in ("pipx install --force 'hanapi[mcp]'", "uv tool install --force 'hanapi[mcp]'",
                        "python -m pip install 'hanapi[mcp]'"):
            self.assertIn(command, done.stderr)

    def test_holiday_arguments(self):
        error = self.cli('run', 'krdata.holidays', '--year', '2027', '--month', '13', code=1)['error']
        self.assertIn('1~12', error['message'])
        self.assertEqual(self.cli('run', 'krdata.holidays', '--year', '2027', '--month', '3', code=1)['error']['code'],
                         'missing_key')

    def test_missing_key_advice_does_not_require_an_account(self):
        name = 'DATA_GO_KR_SERVICE_KEY'
        row = self.cli('doctor', '--key', name)['keys'][name]
        self.assertEqual(row['status'], 'missing')
        self.assertIn('hanapi setup --key ' + name, row['error']['action'])
        self.assertTrue(self.cli('keys')[name]['signup_url'].startswith('https://'))
        self.assertFalse((self.home / '.config').exists())


@unittest.skipUnless(importlib.util.find_spec('fastmcp'), 'Install the mcp extra')
class ServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        with tempfile.TemporaryDirectory() as home:
            server = StdioServerParameters(command=sys.executable, args=['-I', '-m', 'hanapi.cli', 'mcp'],
                                          env={'HOME': home}, cwd=home)
            async with stdio_client(server) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    self.assertEqual({t.name for t in (await session.list_tools()).tools},
                                     {'search_commands', 'run_command', 'doctor'})
                    for tool in (await session.list_tools()).tools:
                        self.assertTrue(tool.annotations.readOnlyHint, tool.name)
                    result = await session.call_tool('search_commands', {'question': '부산 내일 날씨'})
                    self.assertEqual(result.structuredContent['matches'][0]['id'], 'krdata.weather')
                    result = await session.call_tool('run_command', {'command_id': 'gg.search', 'args': ['주차', '--rows', '1']})
                    self.assertTrue(result.structuredContent['ok'])
                    result = await session.call_tool('doctor', {'key': 'DATA_GO_KR_SERVICE_KEY'})
                    self.assertEqual(result.structuredContent['keys']['DATA_GO_KR_SERVICE_KEY']['status'], 'missing')
                    result = await session.call_tool('run_command', {'command_id': 'law.law', 'args': [
                        '--name', '근로기준법', '--article', '제0조', '--md']})
                    self.assertFalse(result.structuredContent['ok'])
                    self.assertIn('invalid_params', result.structuredContent['markdown'])
                    for flag in ('--output', '--ou=x'):
                        result = await session.call_tool('run_command', {'command_id': 'krdata.dart.call', 'args': [flag]})
                        self.assertEqual(result.structuredContent['error']['code'], 'argument_not_allowed')


if __name__ == '__main__':
    unittest.main()
