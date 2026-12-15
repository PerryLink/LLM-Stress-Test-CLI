"""CLI参数解析"""

import click
import asyncio
from llm_stress_test_cli.core import StressTestRunner


@click.command()
@click.option("--url", required=True, help="API端点URL")
@click.option("--concurrency", type=click.IntRange(min=1), default=100, help="并发数（>=1）")
@click.option("--requests", type=click.IntRange(min=1), default=1000, help="总请求数（>=1）")
@click.option("--prompt", default="Hello", help="测试提示词")
@click.option("--timeout", type=click.IntRange(min=1), default=30, help="请求超时时间(秒，>=1)")
@click.option("--api-key", default="", help="API密钥")
@click.option("--model", default="gpt-3.5-turbo", help="模型名称")
@click.option(
    "--request-usage/--no-request-usage",
    default=True,
    help="请求服务端在流式响应中返回 usage（不支持该字段的服务可关闭）",
)
def main(url, concurrency, requests, prompt, timeout, api_key, model, request_usage):
    """LLM压测工具 - 测试大模型的P99延迟和Token生成速度"""
    runner = StressTestRunner(
        url=url,
        concurrency=concurrency,
        total_requests=requests,
        prompt=prompt,
        timeout=timeout,
        api_key=api_key,
        model=model,
        request_usage=request_usage,
    )
    asyncio.run(runner.run())


if __name__ == "__main__":
    main()
