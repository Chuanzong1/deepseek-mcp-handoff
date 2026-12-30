import contextlib
import importlib.util
import io
import json
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SetupAndComparisonTests(unittest.TestCase):
    def test_install_preserves_config_and_is_idempotent(self):
        installer = load_script('install_global')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake_app = root / 'app'
            fake_python = fake_app / '.venv/Scripts/python.exe'
            fake_python.parent.mkdir(parents=True)
            fake_python.write_bytes(b'test only')
            skill = fake_app / 'skills/deepseek-coding'
            skill.mkdir(parents=True)
            (skill / 'SKILL.md').write_text('test skill', encoding='utf-8')
            fake_codex = root / 'codex'
            fake_codex.mkdir()
            original = b'model_provider = "unchanged"\r\n[mcp_servers.other]\r\ncommand = "other-command"\r\n'
            config = fake_codex / 'config.toml'
            config.write_bytes(original)
            with patch.object(installer, 'ROOT', fake_app), patch.object(installer.os, 'environ', {'CODEX_HOME': str(fake_codex)}), contextlib.redirect_stdout(io.StringIO()):
                installer.install()
                updated = config.read_bytes()
                installer.install()
            self.assertTrue(updated.startswith(original))
            self.assertEqual(updated, config.read_bytes())
            parsed = tomllib.loads(updated.decode())
            self.assertEqual(parsed['model_provider'], 'unchanged')
            self.assertEqual(parsed['mcp_servers']['other'], {'command': 'other-command'})
            self.assertEqual(parsed['mcp_servers']['deepseek-coding']['env_vars'], ['DEEPSEEK_API_KEY'])
            self.assertEqual(len(list(fake_codex.glob('*.bak'))), 1)

    def test_comparison_valid_pair_and_reset_rejection(self):
        comparison = load_script('compare_usage')
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            with patch.object(comparison, 'DATA', data), contextlib.redirect_stdout(io.StringIO()) as output:
                for mode, start, end in [('alone', '20', '28'), ('collab', '28', '31')]:
                    shared = ['--pair', 'demo', '--mode', mode, '--reset', 'same-window']
                    comparison.main(['begin', *shared, '--used', start, '--model', 'same-model', '--effort', 'low'])
                    if mode == 'alone':
                        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                            comparison.main(['end', '--pair', 'demo', '--mode', mode, '--reset', 'different-window', '--used', end, '--passed', 'yes'])
                    comparison.main(['end', *shared, '--used', end, '--passed', 'yes'])
                trial = json.loads((data / 'experiments.json').read_text())['demo-collab']
                metadata = {'experiment_id': 'demo-collab', 'started_utc': trial['started_utc'],
                            'prompt_tokens': 100, 'completion_tokens': 20, 'completion_attempts': 1,
                            'estimated_usd_peak': 0.0001}
                (data / 'usage.jsonl').write_text(json.dumps(metadata) + '\n', encoding='utf-8')
                comparison.main(['report', '--pair', 'demo'])
            self.assertIn('62.5%', output.getvalue())
            self.assertIn('100/20', output.getvalue())


if __name__ == '__main__':
    unittest.main()
