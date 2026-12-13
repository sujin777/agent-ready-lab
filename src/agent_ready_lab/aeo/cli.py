"""aeo: 에이전트 노출 진단 CLI."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from . import providers, report, usage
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


def print_usage_rows(rows: list[dict], key: str) -> None:
    for r in rows:
        print(
            f"  {r[key]}: 호출 {r['calls']}회, 입력 {r['input']:,} 토큰 (캐시 읽기 {r['cached']:,}), "
            f"출력 {r['output']:,} 토큰, 비용 {usage.fmt_cost(r)} — {r['billing']}"
        )


def write_reports(qs: QuestionSet, answers: list[Answer], base: Path, title: str | None) -> None:
    result = analyze(qs, answers)
    result["usage"] = usage.answer_usage(answers)
    base.parent.mkdir(parents=True, exist_ok=True)
    base.with_suffix(".md").write_text(report.markdown(result, title), encoding="utf-8")
    base.with_suffix(".html").write_text(report.to_html(result, title), encoding="utf-8")
    for ag in result["agents"]:
        s = result["per_agent"][ag]
        print(
            f"  {ag}: 언급률 {s['mention_rate']}% ({s['mentioned']}/{s['answered']}), 평균 순위 {s['avg_rank'] or '-'}"
        )
    if result["usage"]:
        print("AI 사용량:")
        print_usage_rows(result["usage"], "agent")
    print(f"리포트: {base.with_suffix('.html')}\n        {base.with_suffix('.md')}")


def stamp(qs: QuestionSet) -> str:
    safe = "".join(ch if ch.isalnum() else "-" for ch in qs.brand).strip("-") or "brand"
    return f"{datetime.now():%Y%m%d-%H%M}-{safe}"


def add_brand_opts(p: argparse.ArgumentParser) -> None:
    p.add_argument("questions", help="질문 파일 경로 또는 기본 제공 이름 (running-shoes, dermatology)")
    p.add_argument("--brand", help="진단할 이름 (질문 파일의 brand 대신)")
    p.add_argument("--competitors", help="경쟁사 이름, 쉼표로 구분 (질문 파일 값 대신)")
    p.add_argument("--title", help="리포트 제목")


def build_asker(args: argparse.Namespace) -> tuple[str, providers.Callable[[str], providers.Reply]] | str:
    """(리포트에 쓸 에이전트 이름, 질문 함수) 또는 오류 메시지."""
    if args.provider == "claude-cli":
        if not providers.find_claude():
            return "`claude` CLI 를 찾지 못했습니다. 수동 모드(aeo template / aeo import)를 쓰세요."
        name = args.agent_name or (f"Claude ({args.model})" if args.model else "Claude (claude -p)")
        return name, lambda q: providers.ask_claude_cli(q, web=args.web, model=args.model)

    if not args.model:
        return f"--provider {args.provider} 에는 --model 이 필요합니다 (예: --model gpt-4o-mini, --model llama3.1)."
    if args.web:
        print("참고: --web 은 claude-cli 에서만 동작합니다. 웹 검색 없이 묻습니다.")
    local = args.provider == "ollama"
    base_url = args.base_url or (providers.OLLAMA_URL if local else providers.OPENAI_URL)
    key_env = args.api_key_env or ("" if local else "OPENAI_API_KEY")
    api_key = os.environ.get(key_env) if key_env else None
    if not local and not api_key:
        return f"환경 변수 {key_env} 에 API 키를 넣어 주세요."
    prices = providers.Prices(args.price_in, args.price_out)
    if not local and prices.cost(0, 0) is None:
        print(
            "참고: --price-in / --price-out (USD/100만 토큰)을 넣지 않아 토큰 수만 기록하고 금액은 계산하지 않습니다."
        )
    name = args.agent_name or f"{'Ollama' if local else 'OpenAI'} ({args.model})"
    return name, lambda q: providers.ask_openai_compatible(
        q, args.model, base_url=base_url, api_key=api_key, prices=prices, local=local
    )


def cmd_usage(args: argparse.Namespace) -> int:
    items = usage.read_ledger()
    if args.month:
        items = [i for i in items if str(i.get("ts", "")).startswith(args.month)]
    if not items:
        print(f"기록된 AI 사용량이 없습니다{' (' + args.month + ')' if args.month else ''}. ({usage.ledger_path()})")
        return 0
    print(f"AI 사용량 {'(' + args.month + ')' if args.month else '(전체)'} — 기준: {args.by}")
    rows = usage.summarize(items, args.by)
    print_usage_rows(rows, args.by)
    billed = sum(r["cost"] for r in usage.summarize([i for i in items if i.get("billing") == "api"], args.by))
    equiv = sum(r["cost"] for r in usage.summarize([i for i in items if i.get("billing") == "subscription"], args.by))
    print(f"\n실제 과금(API) 합계: ${billed:.4f}")
    if equiv:
        print(f"구독 사용분 API 환산: ${equiv:.4f} (구독 요금에 포함, 따로 청구되지 않음)")
    unknown = sum(r["unknown_cost"] for r in rows)
    if unknown:
        print(f"단가 미설정으로 금액을 모르는 호출: {unknown}건")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aeo", description="에이전트 노출 진단 (Agent Engine Optimization)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="AI 에게 질문하고 리포트 생성 (AI 사용량 기록)")
    add_brand_opts(r)
    r.add_argument(
        "--provider",
        choices=["claude-cli", "openai", "ollama"],
        default="claude-cli",
        help="claude-cli: 설치된 Claude Code / openai: OpenAI 호환 API (사용량 과금) / ollama: 로컬 모델",
    )
    r.add_argument("--model", help="모델 이름 (claude-cli 는 선택, openai·ollama 는 필수)")
    r.add_argument("--base-url", help="OpenAI 호환 API 주소 (기본: OpenAI 또는 http://localhost:11434/v1)")
    r.add_argument("--api-key-env", help="API 키가 든 환경 변수 이름 (기본 OPENAI_API_KEY)")
    r.add_argument("--price-in", type=float, help="입력 단가 USD/100만 토큰 (openai 금액 계산용)")
    r.add_argument("--price-out", type=float, help="출력 단가 USD/100만 토큰 (openai 금액 계산용)")
    r.add_argument("--max-cost", type=float, help="이번 실행의 비용 상한 USD. 넘으면 남은 질문은 묻지 않음")
    r.add_argument("--web", action="store_true", help="웹 검색 허용 (claude-cli 만, 실제 매장 진단에 권장)")
    r.add_argument("--limit", type=int, help="앞에서부터 N개 질문만")
    r.add_argument("--agent-name", help="리포트에 표시할 에이전트 이름")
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

    u = sub.add_parser("usage", help="누적 AI 사용량·비용 보기")
    u.add_argument("--month", help="YYYY-MM (예: 2026-12)")
    u.add_argument("--by", choices=["provider", "model", "agent", "run", "billing"], default="provider")

    sub.add_parser("list", help="기본 제공 질문 파일 목록")
    cp = sub.add_parser("copy", help="기본 질문 파일을 복사해 내 질문 파일 만들기")
    cp.add_argument("source", help="기본 제공 이름 (running-shoes, dermatology)")
    cp.add_argument("dest", type=Path, help="저장할 경로 (예: my-shop.yaml)")
    args = parser.parse_args(argv)

    if args.cmd == "list":
        for p in sorted(QUESTIONS_DIR.glob("*.yaml")):
            print(f"{p.stem:<16} {p}")
        return 0
    if args.cmd == "usage":
        return cmd_usage(args)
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
        built = build_asker(args)
        if isinstance(built, str):
            print(f"오류: {built}", file=sys.stderr)
            return 2
        agent_name, ask = built
        questions = qs.questions[: args.limit] if args.limit else qs.questions
        extra = []
        if args.web and args.provider == "claude-cli":
            extra.append("웹 검색 허용")
        if args.max_cost is not None:
            extra.append(f"비용 상한 ${args.max_cost}")
        print(f"{len(questions)}개 질문을 {agent_name} 에게 묻습니다{' (' + ', '.join(extra) + ')' if extra else ''}…")

        def progress(n: int, q: str, a: Answer) -> None:
            if a.error:
                print(f"  [{n}/{len(questions)}] 오류: {q} — {a.error[:80]}")
                return
            cost = f"${a.cost_usd:.4f}" if a.cost_usd is not None else "단가 미설정"
            print(f"  [{n}/{len(questions)}] 완료: {q}  (토큰 {a.input_tokens + a.output_tokens:,}, {cost})")

        answers, stopped = providers.run_questions(questions, agent_name, ask, progress, args.max_cost)
        if stopped:
            print(stopped)
        if not answers:
            return 1
        out = args.out or Path("runs") / f"{name}.jsonl"
        save_answers(out, answers)
        usage.record(answers, name)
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
