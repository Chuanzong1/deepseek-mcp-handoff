"""Real stdio handshake and discovery without reading or sending a DeepSeek key."""
import asyncio
import os
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters


async def main():
    root = Path(__file__).resolve().parents[1]
    # No environment enumeration: pass only non-secret process essentials.
    env = {name: os.environ[name] for name in ('PATH', 'SystemRoot', 'TEMP', 'TMP') if name in os.environ}
    # Prevent inheritance of a real key even if the SDK changes its defaults.
    env['DEEPSEEK_API_KEY'] = ''
    env['PYTHONUTF8'] = '1'
    params = StdioServerParameters(command=sys.executable, args=[str(root / 'server.py')], env=env, cwd=str(root))
    async with Client(params) as client:
        result = await client.list_tools()
        assert [tool.name for tool in result.tools] == ['implement_task']
        print('PASS: real stdio initialization and implement_task discovery; no API call.')


if __name__ == '__main__':
    asyncio.run(main())
