import logging
import os
import runpy
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "scripts" / "inventree-token.py"


@pytest.fixture
def run(monkeypatch, capsys, caplog):
    """用替身代替官方库运行脚本，返回退出码或报错、stdout、其余全部输出（stderr 与日志）；替身记下登录时环境中有没有旧令牌。"""

    def run(token, *args):
        seen = {}

        class FakeApi:
            def __init__(self, host, username, password, token_name):
                seen.update(host=host, name=token_name, stale=os.environ.get("INVENTREE_API_TOKEN"))
                if isinstance(token, Exception):
                    raise token
                if token != "inv-abc":
                    # 官方库取不到令牌时把整个响应写进日志
                    logging.getLogger("inventree").error("Token not returned by server: SECRET")
                self.token = token

        monkeypatch.setattr("inventree.api.InvenTreeAPI", FakeApi)
        monkeypatch.setattr(logging.getLogger("inventree"), "filters", [])
        monkeypatch.setenv("INVENTREE_API_TOKEN", "stale")
        monkeypatch.setattr(sys, "argv", [str(SCRIPT), *args])
        code = 0
        try:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        except SystemExit as exc:
            code = exc.code
        output = capsys.readouterr()
        return code, output.out, output.err + caplog.text, seen

    return run


def test_prints_only_the_token_and_ignores_the_one_in_the_environment(run):
    code, out, rest, seen = run("inv-abc")
    assert (code, out, rest) == (0, "inv-abc\n", "")
    assert seen["stale"] is None
    assert seen["name"].startswith("agent-")


def test_every_token_gets_its_own_name_unless_one_is_given(run, monkeypatch):
    """同名的令牌会互相顶掉。"""
    monkeypatch.delenv("INVENTREE_API_HOST", raising=False)
    first, second = run("inv-abc")[3], run("inv-abc")[3]
    assert first["name"] != second["name"]
    assert first["host"] == "http://localhost"
    monkeypatch.setenv("INVENTREE_API_HOST", "http://localhost:8081")
    seen = run("inv-abc", "ci-777-2")[3]
    assert (seen["name"], seen["host"]) == ("ci-777-2", "http://localhost:8081")


def test_a_failed_login_prints_one_line_instead_of_a_traceback(run):
    code, out, rest, _ = run(ConnectionError("Authentication failed"))
    assert str(code).startswith("取令牌失败（")
    assert (out, rest) == ("", "")


@pytest.mark.parametrize("token", [None, "", 98765, "inv-xyz\n", "inv xyz"])
def test_an_unusable_token_fails_with_the_reason_but_without_the_response(run, token):
    code, out, rest, _ = run(token)
    assert "取令牌失败" in str(code)
    assert "Token not returned by server" in rest
    assert out == ""
    for secret in ("SECRET", "98765", "xyz"):
        assert secret not in f"{code}{rest}"
