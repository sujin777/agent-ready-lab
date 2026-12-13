"""aeo: 에이전트 노출 진단 CLI."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from . import providers, report
from .core import Answer, QuestionSet, analyze, load_answers, save_answers

QUESTIONS_DIR = Path(__file__).parent / "questions"


def resolve_questions(arg: str) -> Path:
    p = Path(arg)
    if p.exists():
        return p
    builtin = QUESTIONS_DIR / (arg if arg.endswith(".yaml") else f"{arg}.yaml")
    if builtin.exists():
        return builtin
    names = ", ".join(sorted(x.stem for x in QUESTIONS_DIR.glob("*.yaml")))
    raise SystemExit(f"질문 파일 '{arg}' 을(를) 찾지 못했습니다. 기본 제공: {names}")


def load_qs(args: argparse.Namespace) -> QuestionSet:
    comps = [c.strip() for c in args.competitors.split(",") if c.strip()] if args.competitors else None
    return QuestionSet.load(resolve_questions(args.questions), brand=args.brand, competitors=comps)


def write_reports(qs: QuestionSet, answers: list[Answer], base: Path, title: str | None) -> None:
    result = analyze(qs, answers)
    base.parent.mkdir(parents=True, exist_ok=True)
    base.with_suffix(".md").write_text(report.markdown(result, title), encoding="utf-8")
    base.with_suffix(".html").write_text(report.to_html(result, title), encoding="utf-8")
    for ag in result["agents"]:
        s = result["per_agent"][ag]
        print(
            f"  {ag}: 언급률 {s['mention_rate']}% ({s['mentioned']}/{s['answered']}), 평균 순위 {s['avg_rank'] or '-'}"
        )
    print(f"리포트: {base.with_suffix('.html')}\n        {base.with_suffix('.md')}")


def stamp(qs: QuestionSet) -> str:
    safe = "".join(ch if ch.isalnum() else "-" for ch in qs.brand).strip("-") or "brand"
    return f"{datetime.now():%Y%m%d-%H%M}-{safe}"


def add_brand_opts(p: argparse.ArgumentParser) -> None:
    p.add_argument("questions", help="질문 파일 경로 또는 기본 제공 이름 (running-shoes, dermatology)")
    p.add_argument("--brand", help="진단할 이름 (질문 파일의 brand 대신)")
    p.add_argument("--competitors", help="경쟁사 이름, 쉼표로 구분 (질문 파일 값 대신)")
    p.add_argument("--title", help="리포트 제목")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aeo", description="에이전트 노출 진단 (Agent Engine Optimization)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="Claude Code(claude -p)로 질문하고 리포트 생성")
    add_brand_opts(r)
    r.add_argument("--web", action="store_true", help="웹 검색을 허용 (실제 매장 진단에 권장)")
    r.add_argument("--limit", type=int, help="앞에서부터 N개 질문만")
    r.add_argument("--agent-name", default="Claude (claude -p)", help="리포트에 표시할 에이전트 이름")
    r.add_argument("--out", type=Path, help="결과 저장 경로 (기본 runs/<날짜>-<이름>.jsonl)")

    t = sub.add_parser("template", help="ChatGPT·제미나이 등 수동 입력용 CSV 만들기")
    add_brand_opts(t)
    t.add_argument("--agents", default="ChatGPT,Gemini,메타 뮤즈,네이버", help="열 이름, 쉼표로 구분")
    t.add_argument("--out", type=Path, default=Path("answers.csv"))

    i = sub.add_parser("import", help="채운 CSV 를 결과로 변환하고 리포트 생성")
    add_brand_opts(i)
    i.add_argument("csv", type=Path)
    i.add_argument("--out", type=Path, help="결과 저장 경로 (기본 runs/<날짜>-<이름>.jsonl)")

    rp = sub.add_parser("report", help="저장된 결과 여러 개를 합쳐 리포트 생성")
    add_brand_opts(rp)
    rp.add_argument("runs", type=Path, nargs="+", help="run/import 로 만든 .jsonl")
    rp.add_argument("--out", type=Path, help="리포트 경로 (확장자 없이, 기본 reports/<날짜>-<이름>)")

    sub.add_parser("list", help="기본 제공 질문 파일 목록")
    cp = sub.add_parser("copy", help="기본 질문 파일을 복사해 내 질문 파일 만들기")
    cp.add_argument("source", help="기본 제공 이름 (running-shoes, dermatology)")
    cp.add_argument("dest", type=Path, help="저장할 경로 (예: my-shop.yaml)")
    args = parser.parse_args(argv)

    if args.cmd == "list":
        for p in sorted(QUESTIONS_DIR.glob("*.yaml")):
            print(f"{p.stem:<16} {p}")
        return 0

    if args.cmd == "copy":
        if args.dest.exists():
            print(f"오류: {args.dest} 가 이미 있습니다.", file=sys.stderr)
            return 2
        args.dest.write_text(resolve_questions(args.source).read_text(encoding="utf-8"), encoding="utf-8")
        print(f"{args.dest} 를 만들었습니다. brand, competitors, questions 를 고친 뒤:\n  aeo run {args.dest} --web")
        return 0

    try:
        qs = load_qs(args)
    except ValueError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2

    if args.cmd == "template":
        providers.write_template(args.out, qs.questions, [a.strip() for a in args.agents.split(",") if a.strip()])
        print(
            f"{args.out} 를 만들었습니다. 각 앱에 질문을 그대로 묻고 답을 칸에 붙여 넣은 뒤:\n"
            f"  aeo import {args.questions} {args.out}"
        )
        return 0

    name = stamp(qs)
    if args.cmd == "run":
        if not providers.find_claude():
            print(
                "오류: `claude` CLI 를 찾지 못했습니다. 수동 모드(aeo template / aeo import)를 쓰세요.", file=sys.stderr
            )
            return 2
        questions = qs.questions[: args.limit] if args.limit else qs.questions
        print(f"{len(questions)}개 질문을 {args.agent_name} 에게 묻습니다{' (웹 검색 허용)' if args.web else ''}…")

        def progress(n: int, q: str, a: Answer) -> None:
            mark = "오류" if a.error else "완료"
            print(f"  [{n}/{len(questions)}] {mark}: {q}")

        answers = providers.run_questions(
            questions, args.agent_name, lambda q: providers.ask_claude_cli(q, web=args.web), progress
        )
        out = args.out or Path("runs") / f"{name}.jsonl"
        save_answers(out, answers)
        print(f"결과: {out}")
        write_reports(qs, answers, Path("reports") / name, args.title)
    elif args.cmd == "import":
        answers = providers.read_template(args.csv)
        if not answers:
            print("오류: CSV 에 채워진 답이 없습니다.", file=sys.stderr)
            return 2
        out = args.out or Path("runs") / f"{name}-manual.jsonl"
        save_answers(out, answers)
        print(f"답 {len(answers)}개를 가져왔습니다: {out}")
        write_reports(qs, answers, Path("reports") / f"{name}-manual", args.title)
    elif args.cmd == "report":
        write_reports(qs, load_answers(args.runs), args.out or Path("reports") / name, args.title)
    return 0


if __name__ == "__main__":
    sys.exit(main())
