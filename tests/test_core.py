import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from deepseek_core import FileSlice, TaskError, build_context, build_result


class ContextAndPatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / 'app.py').write_text('def add(a, b):\n    return a - b\n', encoding='utf-8')

    def context(self, files=None, new_files=None, **kwargs):
        return build_context(str(self.root), 'Fix addition and add tests',
                             files if files is not None else [FileSlice(path='app.py')],
                             new_files or [], kwargs.get('constraints', ''), '', '')

    def answer(self, edits):
        return {'edits': edits, 'summary': 'Fix arithmetic', 'tests': ['Run tests'], 'needs_context': []}

    def test_patch_roundtrip_without_server_writes(self):
        # Include CRLF, a Unicode/spaced path and missing final newline.
        name = '测试 file.py'
        (self.root / name).write_bytes('x = 1\r\ny = 2'.encode('utf-8'))
        context = self.context(files=[FileSlice(path=name)], new_files=['tests/test_add.py'])
        originals = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        result = build_result(context, self.answer([
            {'path': name, 'old': 'x = 1', 'new': 'x = 3'},
            {'path': name, 'old': 'y = 2', 'new': 'y = 4'},
            {'path': 'tests/test_add.py', 'old': '', 'new': 'assert 1 + 1 == 2\n'}]))
        self.assertEqual(originals, {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        self.assertIsNone(result['base_sha256']['tests/test_add.py'])
        if not shutil.which('git'):
            self.skipTest('git unavailable')
        # These writes are test acceptance by Codex, not MCP writes.
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True, capture_output=True)
        patch = result['patch'].encode('utf-8')
        subprocess.run(['git', '-c', 'core.autocrlf=false', 'apply', '--check', '--ignore-space-change', '-'],
                       input=patch, cwd=self.root, check=True, capture_output=True)
        subprocess.run(['git', '-c', 'core.autocrlf=false', 'apply', '--ignore-space-change', '-'],
                       input=patch, cwd=self.root, check=True, capture_output=True)
        self.assertEqual((self.root / name).read_text(encoding='utf-8'), 'x = 3\ny = 4')
        self.assertEqual((self.root / 'tests/test_add.py').read_text(), 'assert 1 + 1 == 2\n')

    def test_no_newline_patch(self):
        (self.root / 'app.py').write_text('x = 1', encoding='utf-8')
        result = build_result(self.context(), self.answer([{'path': 'app.py', 'old': '1', 'new': '2'}]))
        self.assertIn('\\ No newline at end of file', result['patch'])

    def test_blocked_paths_and_traversal(self):
        for name in ['../outside.py', '/outside.py', 'C:/outside.py', '.env', '.git/config',
                     '.aws/credentials', 'node_modules/x.js', 'auth.json', 'secret.key',
                     'src/../../escape.py', './app.py', 'src\\x.py']:
            with self.subTest(name=name), self.assertRaises(TaskError):
                self.context(files=[], new_files=[name])

    def test_symlink_escape(self):
        with tempfile.TemporaryDirectory() as outside:
            target = Path(outside) / 'outside.py'
            target.write_text('secret', encoding='utf-8')
            try:
                (self.root / 'link.py').symlink_to(target)
            except OSError:
                self.skipTest('Windows symlink privilege unavailable')
            with self.assertRaises(TaskError):
                self.context(files=[FileSlice(path='link.py')])

    def test_secret_and_size_rejected(self):
        (self.root / 'app.py').write_text('key = "sk-' + 'A' * 30 + '"', encoding='utf-8')
        with self.assertRaises(TaskError):
            self.context()
        (self.root / 'app.py').write_text('a' * 60_000, encoding='utf-8')
        with self.assertRaises(TaskError):
            self.context()

    def test_only_selected_ranges_can_change(self):
        context = self.context(files=[FileSlice(path='app.py', start_line=1, end_line=1)])
        self.assertNotIn('return', json.dumps(context.payload))
        with self.assertRaises(TaskError):
            build_result(context, self.answer([{'path': 'app.py', 'old': 'return a - b', 'new': 'return a + b'}]))

    def test_ambiguous_overlapping_and_unknown_edits(self):
        (self.root / 'app.py').write_text('abcdef abcdef\n', encoding='utf-8')
        with self.assertRaises(TaskError):
            build_result(self.context(), self.answer([{'path': 'app.py', 'old': 'abcdef', 'new': 'new'}]))
        (self.root / 'app.py').write_text('abcdef\n', encoding='utf-8')
        with self.assertRaises(TaskError):
            build_result(self.context(), self.answer([
                {'path': 'app.py', 'old': 'abc', 'new': 'xyz'},
                {'path': 'app.py', 'old': 'bcde', 'new': 'wxyz'}]))
        with self.assertRaises(TaskError):
            build_result(self.context(), self.answer([{'path': 'other.py', 'old': '', 'new': 'hello'}]))

    def test_stale_source_rejected(self):
        context = self.context()
        (self.root / 'app.py').write_text('user changed this\n', encoding='utf-8')
        with self.assertRaises(TaskError):
            build_result(context, self.answer([{'path': 'app.py', 'old': 'a - b', 'new': 'a + b'}]))

    def test_context_request_cannot_hide_partial_patch(self):
        answer = self.answer([])
        answer['needs_context'] = ['Supply call site']
        self.assertEqual(build_result(self.context(), answer)['status'], 'needs_context')
        answer['edits'] = [{'path': 'app.py', 'old': 'a - b', 'new': 'a + b'}]
        with self.assertRaises(TaskError):
            build_result(self.context(), answer)


if __name__ == '__main__':
    unittest.main()
