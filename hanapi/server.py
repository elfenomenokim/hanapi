"""Three stdio tools. Each call has its own provider state and cannot start setup."""
import json
from importlib.metadata import version
import subprocess
import sys

from fastmcp import FastMCP

# Every tool only reads. Clients such as Codex run read-only tools without asking each time.
READ = {'readOnlyHint': True, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': True}
mcp = FastMCP('hanapi', version=version('hanapi'), instructions=(
    'Live data from South Korean government agencies. Use it before a web search when a question is about Korea and '
    'asks for: weather forecasts, warnings or air quality; apartment sale prices and rents; laws, articles and court cases; '
    'buses, subways and trains; company filings, stock closes and dividends; economic and population statistics; hospitals, '
    'medicines and food safety; public holidays, exams, festivals and box office; travel alerts; patents. '
    'Call search_commands with the question first, then run_command with the command it returns. '
    'For these questions the answer comes from the agency itself, so there is no need to search the web first. '
    'If a key is missing, tell the user which key and where to get it.'))


def invoke(*args):
    try:
        completed = subprocess.run([sys.executable, '-I', '-m', 'hanapi.cli', *args],
                                   capture_output=True, encoding='utf-8', timeout=100)
        if '--md' in args and completed.stdout.strip() and not completed.stdout.startswith('{'):
            return {'ok': completed.returncode == 0, 'markdown': completed.stdout.strip()}
        return json.loads(completed.stdout)
    except subprocess.TimeoutExpired:
        return {'ok': False, 'error': {'code': 'timeout'}}
    except (ValueError, OSError):
        return {'ok': False, 'error': {'code': 'invalid_args', 'action': 'Check command ID and arguments.'}}


@mcp.tool(annotations={**READ, 'openWorldHint': False})
def search_commands(question: str) -> dict:
    """Find the official South Korean data source for a question: weather, air quality, apartment prices, laws,
    buses, company filings, stock closes, statistics, hospitals, holidays and more. Start here.

    Pass the question in Korean. Works offline and returns commands for run_command with an example; the example
    is not a result."""
    return invoke('ask', '--', question)


@mcp.tool(annotations=READ)
def run_command(command_id: str, args: list[str]) -> dict:
    """Fetch the live answer from the Korean agency with a command from search_commands.

    Give the ID and separate argument tokens, e.g. gg.search and ["주차","--limit","2"]."""
    # argparse accepts long-option abbreviations. Never let an MCP client save an archive.
    for arg in args:
        flag = arg.split('=', 1)[0]
        if (flag.startswith('--') and '--output'.startswith(flag)) or flag in ('-h', '--help', '--all'):
            return {'ok': False, 'error': {'code': 'argument_not_allowed'}}
    return invoke('run', '--', command_id, *args)


@mcp.tool(annotations=READ)
def doctor(key: str | None = None) -> dict:
    """Check provider credentials without returning secrets. Pass the variable name, not its value."""
    return invoke('doctor', *(['--key', key] if key else []))


def serve():
    mcp.run(transport='stdio', show_banner=False)
