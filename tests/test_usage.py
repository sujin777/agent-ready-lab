import json
import os
import stat
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from agent_ready_lab.aeo import cli, providers, usage
from agent_ready_lab.aeo.providers import Prices, Reply


class FakeOpenAI(BaseHTTPRequestHandler):
    calls: list[dict] = []

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeOpenAI.calls.append({"auth": self.headers.get("Authorization"), "body": body})
        if body["model"] == "broken":
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"error":"bad key"}')
            return
        payload = {
            "model": body["model"] + "-2026",
            "choices": [{"message": {"content": "데모 러닝샵과 나이키를 추천합니다"}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 500, "prompt_tokens_details": {"cached_tokens": 200}},
        }
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def fake_api():
    FakeOpenAI.calls = []
    server = HTTPServer(("127.0.0.1", 0), FakeOpenAI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()


def test_parse_claude_json_usage(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    out = json.dumps(
        {
            "is_error": False,
            "result": " 답 ",
            "total_cost_usd": 0.08,
            "usage": {
                "input_tokens": 2,
                "cache_creation_input_tokens": 9000,
                "cache_read_input_tokens": 14000,
                "output_tokens": 5,
            },
            "modelUsage": {"claude-x": {}},
        }
    )
    r = providers.parse_claude_json(out)
    assert (r.text, r.input_tokens, r.cached_tokens, r.output_tokens, r.cost_usd) == ("답", 9002, 14000, 5, 0.08)
    assert r.billing == "subscription" and r.model == "claude-x"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert providers.parse_claude_json(out).billing == "api"
    with pytest.raises(RuntimeError, match="limit"):
        providers.parse_claude_json(json.dumps({"is_error": True, "result": "usage limit reached"}))


def test_openai_compatible_cost(fake_api):
    r = providers.ask_openai_compatible("질문", "gpt-test", base_url=fake_api, api_key="k", prices=Prices(2.0, 8.0))
    assert r.text.startswith("데모") and r.model == "gpt-test-2026" and r.billing == "api"
    assert (r.input_tokens, r.output_tokens, r.cached_tokens) == (1000, 500, 200)
    assert r.cost_usd == pytest.approx((1000 * 2 + 500 * 8) / 1e6)
    assert FakeOpenAI.calls[-1]["auth"] == "Bearer k"
    assert providers.ask_openai_compatible("q", "m", base_url=fake_api).cost_usd is None  # 단가 미설정
    local = providers.ask_openai_compatible("q", "llama", base_url=fake_api, local=True)
    assert local.cost_usd == 0.0 and local.billing == "local" and local.provider == "ollama"
    with pytest.raises(RuntimeError, match="401"):
        providers.ask_openai_compatible("q", "broken", base_url=fake_api)


def test_max_cost_stops_early():
    def ask(q):
        return Reply(text=q, provider="openai", billing="api", cost_usd=0.4)

    answers, stopped = providers.run_questions(["a", "b", "c", "d"], "X", ask, max_cost_usd=0.75)
    assert [a.question for a in answers] == ["a", "b"]
    assert "비용 상한" in stopped and "$0.8000" in stopped


def test_cli_openai_run_records_usage(fake_api, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MY_KEY", "secret")
    args = ["run", "running-shoes", "--limit", "2", "--provider", "openai", "--model", "gpt-test"]
    args += ["--base-url", fake_api, "--api-key-env", "MY_KEY", "--price-in", "2", "--price-out", "8"]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "AI 사용량:" in out and "$0.0120" in out and "사용량 과금" in out
    md = next(Path("reports").glob("*.md")).read_text(encoding="utf-8")
    assert "| OpenAI (gpt-test) | 2 | 2,000 (400) | 1,000 | $0.0120 |" in md
    assert "secret" not in usage.ledger_path().read_text(encoding="utf-8")

    assert cli.main(["usage", "--by", "model"]) == 0
    out = capsys.readouterr().out
    assert "gpt-test-2026: 호출 2회" in out and "실제 과금(API) 합계: $0.0120" in out
    assert cli.main(["usage", "--month", "1999-01"]) == 0
    assert "없습니다" in capsys.readouterr().out


def test_cli_errors_for_missing_model_or_key(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert cli.main(["run", "running-shoes", "--provider", "openai"]) == 2
    assert "--model" in capsys.readouterr().err
    assert cli.main(["run", "running-shoes", "--provider", "openai", "--model", "m"]) == 2
    assert "OPENAI_API_KEY" in capsys.readouterr().err


def test_cli_ollama_is_free(fake_api, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    args = ["run", "running-shoes", "--limit", "1", "--provider", "ollama", "--model", "llama", "--base-url", fake_api]
    assert cli.main(args) == 0
    assert "$0.0000 — 로컬 모델" in capsys.readouterr().out


@pytest.mark.skipif(sys.platform == "win32", reason="가짜 claude 스크립트는 POSIX 셸용")
def test_claude_model_flag_is_passed(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "claude"
    fake.write_text(
        '#!/bin/sh\necho "{\\"is_error\\":false,\\"result\\":\\"$*\\",\\"total_cost_usd\\":0.01,\\"usage\\":{}}"\n',
        encoding="utf-8",
    )
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    r = providers.ask_claude_cli("질문", model="haiku")
    assert "--model haiku" in r.text and "--output-format json" in r.text
