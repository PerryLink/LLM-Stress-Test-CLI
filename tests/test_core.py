"""测试核心压测引擎"""

import asyncio
import io
from unittest.mock import patch

import pytest
from rich.console import Console

from llm_stress_test_cli.core import RequestMetrics, StressTestRunner


def test_request_metrics_creation():
    metric = RequestMetrics()
    assert metric.ttft == 0.0
    assert metric.total_latency == 0.0
    assert metric.tokens_generated == 0
    assert metric.success is False
    assert metric.error is None


def test_request_metrics_with_values():
    metric = RequestMetrics(
        ttft=0.1,
        total_latency=1.5,
        tokens_generated=50,
        success=True
    )
    assert metric.ttft == 0.1
    assert metric.total_latency == 1.5
    assert metric.tokens_generated == 50
    assert metric.success is True


class FakeContent:
    def __init__(self, lines):
        self._iterator = iter(lines)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self._iterator)
        except StopIteration:
            raise StopAsyncIteration


class FakeResponse:
    def __init__(self, lines):
        self.content = FakeContent(lines)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def raise_for_status(self):
        pass


class FakeSession:
    def __init__(self, lines):
        self.lines = lines
        self.payload = None

    def post(self, url, json=None, headers=None, timeout=None):
        self.payload = json
        return FakeResponse(self.lines)


def make_runner(**overrides):
    kwargs = dict(
        url="http://localhost/v1/chat/completions",
        concurrency=1,
        total_requests=1,
        prompt="Hello",
        timeout=30,
        api_key="",
        model="test-model",
    )
    kwargs.update(overrides)
    return StressTestRunner(**kwargs)


def test_constructor_validates_limits():
    with pytest.raises(ValueError):
        make_runner(concurrency=0)
    with pytest.raises(ValueError):
        make_runner(concurrency=-1)
    with pytest.raises(ValueError):
        make_runner(total_requests=0)
    with pytest.raises(ValueError):
        make_runner(timeout=0)


def test_role_only_chunk_does_not_set_ttft():
    lines = [
        b'data: {"choices":[{"delta":{"role":"assistant"}}]}\n',
        b"data: [DONE]\n",
    ]
    runner = make_runner()
    session = FakeSession(lines)

    with patch(
        "llm_stress_test_cli.core.time.time",
        side_effect=[100.0, 100.05, 100.2],
    ):
        metric = asyncio.run(runner._send_request(session))

    assert metric.success is True
    # Role-only chunks must not start the TTFT clock.
    assert metric.ttft == 0.0
    assert metric.content_chunks == 0
    assert metric.tokens_generated == 0
    assert metric.token_source == "chunks"
    assert session.payload["stream_options"] == {"include_usage": True}


def test_content_chunks_and_usage_are_parsed():
    lines = [
        b'data: {"choices":[{"delta":{"role":"assistant"}}]}\n',
        b'data: {"choices":[{"delta":{"content":"hel"}}]}\n',
        b'data: {"choices":[{"delta":{"content":"lo"}}]}\n',
        b'data: {"choices":[],"usage":{"completion_tokens":9}}\n',
        b"data: [DONE]\n",
    ]
    runner = make_runner()
    session = FakeSession(lines)

    with patch(
        "llm_stress_test_cli.core.time.time",
        side_effect=[100.0, 100.7, 100.9],
    ):
        metric = asyncio.run(runner._send_request(session))

    assert metric.success is True
    assert metric.ttft == pytest.approx(0.7)
    assert metric.total_latency == pytest.approx(0.9)
    assert metric.content_chunks == 2
    assert metric.tokens_generated == 9
    assert metric.token_source == "usage"


def test_empty_content_chunks_are_not_counted():
    lines = [
        b'data: {"choices":[{"delta":{"content":""}}]}\n',
        b"data: [DONE]\n",
    ]
    runner = make_runner()
    session = FakeSession(lines)

    with patch(
        "llm_stress_test_cli.core.time.time",
        side_effect=[10.0, 10.5],
    ):
        metric = asyncio.run(runner._send_request(session))

    assert metric.success is True
    assert metric.ttft == 0.0
    assert metric.content_chunks == 0
    assert metric.tokens_generated == 0


def test_chunk_fallback_without_usage():
    lines = [
        b'data: {"choices":[{"delta":{"content":"a"}}]}\n',
        b'data: {"choices":[{"delta":{"content":""}}]}\n',
        b'data: {"choices":[{"delta":{"content":"bc"}}]}\n',
        b"data: [DONE]\n",
    ]
    runner = make_runner()
    session = FakeSession(lines)

    with patch(
        "llm_stress_test_cli.core.time.time",
        side_effect=[1.0, 1.1, 1.2],
    ):
        metric = asyncio.run(runner._send_request(session))

    assert metric.tokens_generated == 2
    assert metric.token_source == "chunks"


def test_request_usage_can_be_disabled():
    runner = make_runner(request_usage=False)
    session = FakeSession([b"data: [DONE]\n"])

    with patch(
        "llm_stress_test_cli.core.time.time",
        side_effect=[1.0, 1.2],
    ):
        asyncio.run(runner._send_request(session))

    assert "stream_options" not in session.payload


def test_final_report_prints_token_metrics():
    buffer = io.StringIO()
    runner = make_runner(total_requests=2)
    runner.console = Console(file=buffer, width=200)
    runner.metrics = [
        RequestMetrics(
            ttft=0.1,
            total_latency=1.0,
            tokens_generated=50,
            token_source="usage",
            success=True,
        ),
        RequestMetrics(
            ttft=0.2,
            total_latency=2.0,
            tokens_generated=70,
            token_source="usage",
            success=True,
        ),
    ]
    runner.completed = 2
    runner.success_count = 2

    runner._print_final_report()
    output = buffer.getvalue()

    assert "平均Token数: 60.0" in output
    assert "Token/s: 40.0" in output
    assert "注意" not in output


def test_final_report_warns_for_chunk_fallback_tokens():
    buffer = io.StringIO()
    runner = make_runner(total_requests=1)
    runner.console = Console(file=buffer, width=200)
    runner.metrics = [
        RequestMetrics(
            ttft=0.1,
            total_latency=1.0,
            tokens_generated=3,
            token_source="chunks",
            success=True,
        )
    ]
    runner.completed = 1
    runner.success_count = 1

    runner._print_final_report()
    output = buffer.getvalue()

    assert "平均Token数: 3.0" in output
    assert "注意" in output
    assert "SSE chunk" in output
