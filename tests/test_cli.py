"""测试 CLI 参数校验"""

import pytest
from click.testing import CliRunner

from llm_stress_test_cli.cli import main


@pytest.mark.parametrize(
    "args",
    [
        ["--concurrency", "0"],
        ["--concurrency", "-1"],
        ["--requests", "0"],
        ["--requests", "-5"],
        ["--timeout", "0"],
    ],
)
def test_cli_rejects_non_positive_values(args):
    result = CliRunner().invoke(
        main, ["--url", "http://localhost/v1/chat/completions", *args]
    )
    assert result.exit_code == 2, result.output
    assert "Invalid value" in result.output


def test_cli_help_lists_usage_option():
    result = CliRunner().invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "--request-usage" in result.output
