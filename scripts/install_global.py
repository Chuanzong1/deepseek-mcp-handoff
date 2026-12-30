"""Add one global MCP entry and one skill, preserving all other configuration."""
from __future__ import annotations

import json
import os
import shutil
import tomllib
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def install() -> None:
    codex_root = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
    config = codex_root / 'config.toml'
    skill = codex_root / 'skills' / 'deepseek-coding'
    python = ROOT / '.venv' / 'Scripts' / 'python.exe'
    if not python.is_file():
        raise SystemExit('Create the local virtual environment before installing.')
    original = config.read_bytes() if config.exists() else b''
    parsed = tomllib.loads(original.decode('utf-8-sig'))
    settings = {'command': str(python), 'args': [str(ROOT / 'server.py')],
                'cwd': str(ROOT), 'env_vars': ['DEEPSEEK_API_KEY'],
                'startup_timeout_sec': 20, 'tool_timeout_sec': 180, 'enabled': True,
                'enabled_tools': ['implement_task']}
    existing = parsed.get('mcp_servers', {}).get('deepseek-coding')
    if existing is not None and existing != settings:
        raise SystemExit('A different deepseek-coding MCP entry exists; refusing to overwrite it.')
    source = ROOT / 'skills' / 'deepseek-coding'
    if skill.exists():
        actual = {p.relative_to(skill): p.read_bytes() for p in skill.rglob('*') if p.is_file()}
        expected = {p.relative_to(source): p.read_bytes() for p in source.rglob('*') if p.is_file()}
        if actual != expected:
            raise SystemExit('An existing different deepseek-coding skill needs manual review.')
    if existing is None:
        lines = ['\n\n[mcp_servers.deepseek-coding]']
        for key, value in settings.items():
            lines.append(f'{key} = {json.dumps(value, ensure_ascii=False)}')
        updated = original + ('\n'.join(lines) + '\n').encode('utf-8')
        check = tomllib.loads(updated.decode('utf-8-sig'))
        removed = check['mcp_servers'].pop('deepseek-coding')
        if 'mcp_servers' not in parsed:
            check.pop('mcp_servers')
        if check != parsed or removed != settings:
            raise SystemExit('Configuration preservation check failed.')
        codex_root.mkdir(parents=True, exist_ok=True)
        if config.exists():
            backup = config.with_name('config.toml.before-deepseek-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '.bak')
            shutil.copy2(config, backup)
            print('Preserved config backup: ' + str(backup))
        # Protect against an unrelated concurrent settings edit.
        if (config.read_bytes() if config.exists() else b'') != original:
            raise SystemExit('Configuration changed concurrently; retry after review.')
        config.write_bytes(updated)
    if not skill.exists():
        shutil.copytree(source, skill)
    print('Installed global MCP: deepseek-coding (existing settings preserved).')
    print('Installed global skill: ' + str(skill))
    print('Key values and authentication files were not inspected.')


if __name__ == '__main__':
    install()
