"""Transport regression tests. These simulate each failure without calling the relay."""
import unittest
from unittest.mock import Mock, patch

import httpx

import agent


@patch.object(agent, "OFFICIAL_KEY", "test-token-only")
@patch.object(agent.time, "sleep")
@patch.object(httpx.Client, "post", autospec=True)
class TimeoutTests(unittest.TestCase):
    def test_tls_timeout_before_request_recovers_once(self, post, sleep):
        def send(*args, **kwargs):
            trace = kwargs["extensions"]["trace"]
            trace("proxy.start_tls.started", {})
            if post.call_count == 1:
                raise httpx.ConnectTimeout("test")
            trace("http11.send_request_headers.started", {"request": Mock(method=b"POST")})
            return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})
        post.side_effect = send
        with self.assertLogs("kitchen.network") as captured:
            _, report = agent.request([], provider="official")
        self.assertEqual(report["connectionAttempts"], 2)
        first, second = [call.args[0] for call in post.call_args_list]
        self.assertIsNot(first, second)
        self.assertTrue(first.is_closed and second.is_closed)
        self.assertIn("phase=tls", captured.output[0])
        self.assertIn("retry=True", captured.output[0])
        self.assertEqual(sleep.call_count, 1)

    @patch.multiple(agent, RELAY_KEY="test-relay-only", RELAY_ENDPOINT="https://relay.example.invalid/v1/chat/completions")
    def test_proxy_tunnel_timeout_limited(self, post, sleep):
        def send(*args, **kwargs):
            kwargs["extensions"]["trace"]("http11.receive_response_headers.started", {"request": Mock(method=b"CONNECT")})
            raise httpx.ReadTimeout("proxy")
        post.side_effect = send
        with self.assertLogs("kitchen.network"), self.assertRaisesRegex(agent.AgentError, "建立代理连接超时.*已重连一次"):
            agent.request([], provider="relay")
        self.assertEqual(post.call_count, 2)
        for call in post.call_args_list:
            self.assertEqual(call.args[1], agent.RELAY_ENDPOINT)
            self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer test-relay-only")

    def test_no_replay_after_submission(self, post, sleep):
        for event, expected in [("send_request_headers", "发送请求"), ("receive_response_headers", "等待模型响应"),
                                ("receive_response_body", "接收模型结果")]:
            def send(*args, **kwargs):
                trace = kwargs["extensions"]["trace"]
                trace("http11.send_request_headers.started", {"request": Mock(method=b"POST")})
                trace("http11." + event + ".started", {})
                raise httpx.ReadTimeout("private-error")
            post.reset_mock()
            post.side_effect = send
            with self.assertLogs("kitchen.network") as logs, self.assertRaisesRegex(agent.AgentError, expected + "超时.*未自动重发"):
                agent.request([{"role": "user", "content": "private-message"}], provider="official")
            self.assertEqual(post.call_count, 1)
            self.assertNotIn("private", str(logs.output))
            self.assertNotIn("test-token-only", str(logs.output))
        sleep.assert_not_called()

    def test_indeterminate_and_server_failures_not_retried(self, post, sleep):
        for exception in [httpx.ReadTimeout, httpx.ProxyError, httpx.ConnectError, httpx.RemoteProtocolError]:
            post.reset_mock()
            post.side_effect = exception("test")
            with self.assertLogs("kitchen.network"), self.assertRaises(agent.AgentError):
                agent.request([], provider="official")
            self.assertEqual(post.call_count, 1)
        post.reset_mock()
        post.side_effect = None
        post.return_value = httpx.Response(504)
        with self.assertLogs("kitchen.network"), self.assertRaisesRegex(agent.AgentError, "HTTP 504"):
            agent.request([], provider="official")
        self.assertEqual(post.call_count, 1)
        sleep.assert_not_called()
