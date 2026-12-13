"""진단 결과를 Markdown / HTML 리포트로 만든다."""

from __future__ import annotations

import html
from typing import Any

from .usage import fmt_cost


def _rank(r: dict[str, Any]) -> str:
    if r["error"]:
        return "오류"
    return f"{r['rank']}번째" if r["mentioned"] else "언급 없음"


def markdown(result: dict[str, Any], title: str | None = None) -> str:
    qs = result["question_set"]
    lines = [
        f"# {title or '에이전트 노출 진단 리포트'}",
        "",
        f"- 업종: {qs['industry']}",
        f"- 진단 대상: **{qs['brand']}**",
        f"- 경쟁사: {', '.join(qs['competitors']) or '-'}",
        f"- 질문 수: {len(qs['questions'])}",
        "",
        "## 요약",
        "",
        "| 에이전트 | 언급률 | 언급 수 | 평균 순위 | 가장 많이 언급된 이름 |",
        "|---|---|---|---|---|",
    ]
    for ag in result["agents"]:
        s = result["per_agent"][ag]
        top = ", ".join(f"{n}({c})" for n, c in s["share_of_voice"][:3]) or "-"
        lines.append(
            f"| {ag} | {s['mention_rate']}% | {s['mentioned']}/{s['answered']} | {s['avg_rank'] or '-'} | {top} |"
        )
    if result.get("usage"):
        lines += [
            "",
            "## AI 사용량",
            "",
            "| 에이전트 | 호출 | 입력 토큰 (캐시 읽기) | 출력 토큰 | 비용 | 과금 방식 |",
            "|---|---|---|---|---|---|",
        ]
        for u in result["usage"]:
            lines.append(
                f"| {u['agent']} | {u['calls']} | {u['input']:,} ({u['cached']:,}) | {u['output']:,} | "
                f"{fmt_cost(u)} | {u['billing']} |"
            )
    lines += ["", "## 질문별 결과", ""]
    for ag in result["agents"]:
        lines += [f"### {ag}", "", "| 질문 | 결과 | 언급된 이름 |", "|---|---|---|"]
        for r in (r for r in result["rows"] if r["agent"] == ag):
            names = ", ".join(r["mentioned_names"]) or (r["error"][:60] if r["error"] else "-")
            lines.append(f"| {r['question']} | {_rank(r)} | {names} |")
        lines.append("")
    return "\n".join(lines)


CSS = """
body{font-family:'Malgun Gothic','Apple SD Gothic Neo',sans-serif;max-width:1000px;margin:32px auto;
padding:0 16px;color:#1f2328;line-height:1.5}
h1{font-size:24px}h2{margin-top:32px;font-size:19px}h3{font-size:16px;margin-top:24px}
table{border-collapse:collapse;width:100%;margin:8px 0;font-size:14px}
th,td{border:1px solid #d0d7de;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#f6f8fa}.meta{color:#59636e}.bar{background:#eaeef2;border-radius:4px;height:10px;width:120px;
display:inline-block;vertical-align:middle;margin-right:6px}.bar>span{display:block;height:100%;
background:#2f6feb;border-radius:4px}.hit{color:#1a7f37;font-weight:bold}.miss{color:#9a6700}.err{color:#cf222e}
.snip{color:#59636e;font-size:13px}
"""


def to_html(result: dict[str, Any], title: str | None = None) -> str:
    e = html.escape
    qs = result["question_set"]
    out = [
        f"<!DOCTYPE html><html lang='ko'><head><meta charset='utf-8'><title>{e(title or '에이전트 노출 진단')}"
        f"</title><style>{CSS}</style></head><body>",
        f"<h1>{e(title or '에이전트 노출 진단 리포트')}</h1>",
        f"<p class='meta'>업종: {e(qs['industry'])} · 진단 대상: <b>{e(qs['brand'])}</b> · "
        f"경쟁사: {e(', '.join(qs['competitors']) or '-')} · 질문 {len(qs['questions'])}개</p>",
        "<h2>요약</h2><table><tr><th>에이전트</th><th>언급률</th><th>언급 수</th><th>평균 순위</th>"
        "<th>가장 많이 언급된 이름</th></tr>",
    ]
    for ag in result["agents"]:
        s = result["per_agent"][ag]
        top = ", ".join(f"{n} ({c})" for n, c in s["share_of_voice"][:5]) or "-"
        out.append(
            f"<tr><td>{e(ag)}</td><td><span class='bar'><span style='width:{s['mention_rate']}%'>"
            f"</span></span>{s['mention_rate']}%</td><td>{s['mentioned']}/{s['answered']}"
            f"{' (오류 ' + str(s['errors']) + ')' if s['errors'] else ''}</td>"
            f"<td>{s['avg_rank'] or '-'}</td><td>{e(top)}</td></tr>"
        )
    out.append(
        "</table><p class='meta'>언급률: 우리 이름이 답에 나온 질문의 비율. 평균 순위: 답에 나온 이름들 "
        "가운데 우리가 몇 번째로 나왔는지.</p>"
    )
    if result.get("usage"):
        out.append(
            "<h2>AI 사용량</h2><table><tr><th>에이전트</th><th>호출</th><th>입력 토큰 (캐시 읽기)</th>"
            "<th>출력 토큰</th><th>비용</th><th>과금 방식</th></tr>"
        )
        for u in result["usage"]:
            out.append(
                f"<tr><td>{e(u['agent'])}</td><td>{u['calls']}</td><td>{u['input']:,} ({u['cached']:,})</td>"
                f"<td>{u['output']:,}</td><td>{e(fmt_cost(u))}</td><td>{e(u['billing'])}</td></tr>"
            )
        out.append(
            "</table><p class='meta'>비용은 각 서비스가 알려 준 값 또는 입력한 단가로 계산한 값입니다. "
            "구독제로 쓴 Claude Code 사용분은 API 정가로 환산한 금액이며 따로 청구되지 않습니다.</p>"
        )
    out.append("<h2>질문별 결과</h2>")
    for ag in result["agents"]:
        out.append(f"<h3>{e(ag)}</h3><table><tr><th>질문</th><th>결과</th><th>언급된 이름 / 답 일부</th></tr>")
        for r in (r for r in result["rows"] if r["agent"] == ag):
            cls = "err" if r["error"] else ("hit" if r["mentioned"] else "miss")
            detail = (
                e(r["error"])
                if r["error"]
                else (
                    e(", ".join(r["mentioned_names"]) or "-")
                    + (f"<div class='snip'>{e(r['snippet'])}</div>" if r["snippet"] else "")
                )
            )
            out.append(f"<tr><td>{e(r['question'])}</td><td class='{cls}'>{e(_rank(r))}</td><td>{detail}</td></tr>")
        out.append("</table>")
    out.append("</body></html>")
    return "".join(out)
