import os
import stat
import sys
from pathlib import Path

import pytest

from agent_ready_lab.aeo import cli, providers
from agent_ready_lab.aeo.core import Answer, QuestionSet, analyze, find_mentions

FAKE_CLAUDE = """#!/bin/sh
cat <<'JSON'
{"type":"result","is_error":false,"result":"추천: 데모 러닝샵, 나이키","total_cost_usd":0.0125,
 "usage":{"input_tokens":10,"cache_creation_input_tokens":90,"cache_read_input_tokens":400,"output_tokens":50},
 "modelUsage":{"claude-test":{"costUSD":0.0125}}}
JSON
"""

QS = QuestionSet(
    industry="러닝",
    brand="데모 러닝샵",
    aliases=["데모러닝"],
    competitors=["나이키", "무신사"],
    questions=["q1", "q2", "q3"],
)


def test_mentions_ignore_spacing_and_order_by_position():
    names = {"데모 러닝샵": ["데모 러닝샵", "데모러닝"], "나이키": ["나이키"], "무신사": ["무신사"]}
    text = "무신사나 나이키 공식몰도 좋지만 데모러닝샵 이 전문몰입니다"
    assert [k for k, _ in find_mentions(text, names)] == ["무신사", "나이키", "데모 러닝샵"]


def test_analyze_rates_ranks_and_errors():
    answers = [
        Answer("q1", "A", "데모 러닝샵을 추천합니다. 나이키도 있어요."),
        Answer("q2", "A", "무신사, 그리고 데모 러닝샵"),
        Answer("q3", "A", "나이키 공식몰"),
        Answer("q1", "B", "", error="timeout"),
    ]
    r = analyze(QS, answers)
    a = r["per_agent"]["A"]
    assert a["mention_rate"] == 66.7 and a["mentioned"] == 2 and a["avg_rank"] == 1.5
    assert dict(a["share_of_voice"]) == {"데모 러닝샵": 2, "나이키": 2, "무신사": 1}
    assert r["per_agent"]["B"]["errors"] == 1 and r["per_agent"]["B"]["answered"] == 0


def test_brand_override_drops_aliases(tmp_path):
    p = tmp_path / "q.yaml"
    p.write_text("industry: x\nbrand: A\naliases: [AA]\ncompetitors: [C]\nquestions: [hi]\n", encoding="utf-8")
    qs = QuestionSet.load(p, brand="우리가게")
    assert qs.brand == "우리가게" and qs.aliases == [] and qs.competitors == ["C"]


def test_template_roundtrip(tmp_path):
    csv_path = tmp_path / "a.csv"
    providers.write_template(csv_path, ["질문1", "질문2"], ["ChatGPT", "Gemini"])
    assert csv_path.read_bytes().startswith(b"\xef\xbb\xbf")  # 엑셀용 BOM
    text = csv_path.read_text(encoding="utf-8-sig").replace("질문1,,", "질문1,데모 러닝샵 추천,")
    csv_path.write_text(text, encoding="utf-8-sig")
    answers = providers.read_template(csv_path)
    assert [(a.question, a.agent, a.text) for a in answers] == [("질문1", "ChatGPT", "데모 러닝샵 추천")]


def test_cli_import_writes_reports(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["template", "running-shoes", "--agents", "ChatGPT", "--out", "a.csv"]) == 0
    lines = Path("a.csv").read_text(encoding="utf-8-sig").splitlines()
    lines[1] = lines[1].rstrip(",") + ",러너스클럽과 데모 러닝샵을 추천합니다"
    Path("a.csv").write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    assert cli.main(["import", "running-shoes", "a.csv"]) == 0
    html = next(Path("reports").glob("*.html")).read_text(encoding="utf-8")
    assert "데모 러닝샵" in html and "2번째" in html


@pytest.mark.skipif(sys.platform == "win32", reason="가짜 claude 스크립트는 POSIX 셸용")
def test_cli_run_with_fake_claude(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "claude"
    fake.write_text(FAKE_CLAUDE, encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["run", "running-shoes", "--limit", "2"]) == 0
    md = next(Path("reports").glob("*.md")).read_text(encoding="utf-8")
    assert "100.0%" in md and "| Claude (claude -p) |" in md
    assert len(next(Path("runs").glob("*.jsonl")).read_text(encoding="utf-8").splitlines()) == 2
    # AI 사용량: 질문 2개 × (입력 10+90, 캐시 400, 출력 50, $0.0125)
    assert "## AI 사용량" in md and "| 2 | 200 (800) | 100 | $0.0250 |" in md
    assert "구독" in md


def test_cli_run_without_claude(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert cli.main(["run", "running-shoes"]) == 2
    assert "수동 모드" in capsys.readouterr().err


def test_copy_builtin_questions(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["copy", "dermatology", "mine.yaml"]) == 0
    assert QuestionSet.load(Path("mine.yaml")).brand == "데모피부과"
    assert cli.main(["copy", "dermatology", "mine.yaml"]) == 2
