"""Three stdio tools. Each call has its own provider state and cannot start setup."""
import json
import subprocess
import sys

from fastmcp import FastMCP

mcp = FastMCP('hanapi')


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


@mcp.tool
def search_commands(question: str) -> dict:
    """Match Korean questions offline. An example is not a provider result."""
    return invoke('ask', '--', question)


@mcp.tool
def run_command(command_id: str, args: list[str]) -> dict:
    """Run a catalog ID with separate argument tokens, e.g. gg.search and ["주차","--limit","2"]."""
    # argparse accepts long-option abbreviations. Never let an MCP client save an archive.
    for arg in args:
        flag = arg.split('=', 1)[0]
        if (flag.startswith('--') and '--output'.startswith(flag)) or flag in ('-h', '--help', '--all'):
            return {'ok': False, 'error': {'code': 'argument_not_allowed'}}
    return invoke('run', '--', command_id, *args)


@mcp.tool
def doctor(key: str | None = None) -> dict:
    """Check provider credentials without returning secrets. Pass the variable name, not its value."""
    return invoke('doctor', *(['--key', key] if key else []))


def serve():
    mcp.run(transport='stdio', show_banner=False)
