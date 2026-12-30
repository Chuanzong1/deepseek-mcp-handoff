import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from mcp import Client

import server
from deepseek_core import FileSlice, TaskError


class ServerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'app.py').write_text('x = 1\n', encoding='utf-8')
        self.mock_log = patch.object(server, 'USAGE_LOG', self.root / 'usage.jsonl')
        self.mock_log.start()
        self.addCleanup(self.mock_log.stop)
        self.gate = patch.object(server, 'GATE', asyncio.Semaphore(1))
        self.gate.start()
        self.addCleanup(self.gate.stop)

    async def call(self, **changes):
        args = dict(project_root=str(self.root), task='Change x to two',
                    files=[FileSlice(path='app.py')], new_files=[], constraints='',
                    acceptance='x must be 2', feedback='', effort='none', max_tokens=6000,
                    experiment_id='trial-collab')
        args.update(changes)
        return await server.run_task(**args)

    def completion(self, finish='stop'):
        return {'choices': [{'finish_reason': finish, 'message': {'content': json.dumps({
            'edits': [{'path': 'app.py', 'old': 'x = 1', 'new': 'x = 2'}],
            'summary': 'Change value', 'tests': ['Check x'], 'needs_context': []})}}],
            'usage': {'prompt_tokens': 1000, 'completion_tokens': 100, 'prompt_cache_hit_tokens': 200}}

    async def test_mcp_discovery_and_one_compact_result(self):
        with patch.object(server, 'request_completion', AsyncMock(return_value=self.completion())) as request:
            async with Client(server.mcp) as client:
                tools = await client.list_tools()
                self.assertEqual([tool.name for tool in tools.tools], ['implement_task'])
                result = await client.call_tool('implement_task', {
                    'project_root': str(self.root), 'task': 'Change x to two',
                    'files': [{'path': 'app.py'}]})
                self.assertFalse(result.is_error)
                self.assertEqual(len(result.content), 1)
                body = json.loads(result.content[0].text)
                self.assertEqual(body['status'], 'patch')
                self.assertIn('+x = 2', body['patch'])
                self.assertEqual((self.root / 'app.py').read_text(), 'x = 1\n')
            request.assert_awaited_once()

    async def test_truncation_logs_usage_without_partial_patch(self):
        with patch.object(server, 'request_completion', AsyncMock(return_value=self.completion('length'))):
            result = await self.call()
        self.assertEqual(result['status'], 'error')
        self.assertNotIn('patch', result)
        log = json.loads(server.USAGE_LOG.read_text())
        self.assertEqual(log['completion_tokens'], 100)
        self.assertNotIn('x =', server.USAGE_LOG.read_text())

    async def test_invalid_context_does_not_call_api(self):
        with patch.object(server, 'request_completion', AsyncMock()) as request:
            result = await self.call(files=[FileSlice(path='../secret')])
            self.assertEqual(result['status'], 'error')
            request.assert_not_called()

    async def test_missing_key_only_uses_fake_environment(self):
        with patch.object(server.os, 'environ', {}):
            result = await self.call()
        self.assertEqual(result['status'], 'error')
        self.assertIn('DEEPSEEK_API_KEY missing', result['error'])

    async def test_api_request_parameters_and_error_redaction(self):
        captured = []
        def handler(request):
            captured.append(json.loads(request.content))
            return httpx.Response(401, json={'error': 'fake-secret-should-never-be-returned'})
        original_client = httpx.AsyncClient
        def client(**kwargs):
            return original_client(transport=httpx.MockTransport(handler), **kwargs)
        with patch.object(server.os, 'environ', {'DEEPSEEK_API_KEY': 'fake-test-key'}), patch.object(server.httpx, 'AsyncClient', client):
            with self.assertRaises(TaskError) as error:
                await server.request_completion({'task': 'test'}, 'none', 6000)
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0]['reasoning_effort'], 'none')
        self.assertEqual(captured[0]['response_format'], {'type': 'json_object'})
        self.assertEqual(captured[0]['max_tokens'], 6000)
        self.assertNotIn('fake-secret', str(error.exception))

    async def test_concurrency_is_one(self):
        active, maximum = 0, 0
        async def request(*args):
            nonlocal active, maximum
            active += 1
            maximum = max(maximum, active)
            await asyncio.sleep(0.01)
            active -= 1
            return self.completion()
        with patch.object(server, 'request_completion', request):
            results = await asyncio.gather(self.call(), self.call())
        self.assertEqual(maximum, 1)
        self.assertTrue(all(result['status'] == 'patch' for result in results))


if __name__ == '__main__':
    unittest.main()
