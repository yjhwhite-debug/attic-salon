from __future__ import annotations

import re
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

from app.models import DebatePhase

router = APIRouter(prefix="/api/rooms", tags=["export"])

_AGENT_LABELS = {
    "gemini": "제미나이 (Gemini)",
    "muse": "뮤즈 (Meta Muse)",
    "pickle": "피클 (Pickle)",
}

_PHASE_LABELS = {
    DebatePhase.USER_QUERY: "사용자 질의",
    DebatePhase.USER_INTERJECTION: "사용자 중간 개입",
    DebatePhase.PROPOSAL: "초기 제안",
    DebatePhase.CRITIQUE: "상호 반박 및 보완",
    DebatePhase.SYNTHESIS: "최종 종합",
    DebatePhase.SYSTEM: "시스템 안내",
}


def _safe_filename(title: str, suffix: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n]+', "_", title).strip(" ._")
    if not cleaned:
        cleaned = "attic-salon-debate"
    return f"{cleaned[:60]}_{suffix}.md"


@router.get("/{room_id}/export")
async def export_room_markdown(
    room_id: str,
    request: Request,
    mode: Literal["summary", "full"] = Query(default="full"),
) -> Response:
    db = request.app.state.db
    room = await db.get_room(room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found.")

    messages = await db.list_messages(room_id)

    lines: list[str] = [
        f"# {room.title}",
        "",
        f"- **생성 시각**: {room.created_at}",
        f"- **상태**: {room.status.value} (Round {room.current_round}/{room.max_rounds})",
        f"- **누적 토큰**: {room.used_tokens:,} / {room.token_budget:,}",
        f"- **최종 종합 에이전트**: {_AGENT_LABELS.get(room.synthesizer_agent, room.synthesizer_agent)}",
        "",
        "## 원본 질의",
        "",
        room.topic,
        "",
    ]

    if room.final_result_md:
        lines.extend(
            [
                "---",
                "",
                room.final_result_md.strip(),
                "",
            ]
        )
    elif mode == "summary":
        lines.extend(
            [
                "---",
                "",
                "> 아직 최종 합의 결론이 생성되지 않았습니다.",
                "",
            ]
        )

    if mode == "full":
        lines.extend(["---", "", "## 전체 토론 기록", ""])
        current_round: int | None = None
        for msg in messages:
            if msg.phase == DebatePhase.USER_QUERY and msg.round_no == 0:
                continue
            if msg.round_no != current_round and msg.round_no > 0:
                current_round = msg.round_no
                lines.append(f"### Round {current_round}")
                lines.append("")

            phase_label = _PHASE_LABELS.get(msg.phase, msg.phase.value)
            if msg.sender_type == "user":
                speaker = f"사용자 · {phase_label}"
            elif msg.sender_type == "system":
                speaker = f"시스템 · {phase_label}"
            else:
                agent_label = _AGENT_LABELS.get(msg.agent_id or "", msg.agent_id or "AI")
                speaker = f"{agent_label} · {phase_label}"

            lines.append(f"#### {speaker}")
            lines.append("")
            lines.append(msg.content.strip())
            lines.append("")

    ws_files = await db.list_workspace_latest(room_id)
    if ws_files:
        lines.extend(["---", "", "## 공용 작업공간 파일 (최신본)", ""])
        for wf in ws_files:
            lines.append(
                f"### {wf['filename']} (v{wf['version']} · 작성: {wf['author_agent']})"
            )
            lines.append("")
            lines.append("```")
            lines.append(str(wf["content"]).rstrip())
            lines.append("```")
            lines.append("")

    md_content = "\n".join(lines).strip() + "\n"
    suffix = "summary" if mode == "summary" else "full"
    filename = _safe_filename(room.title, suffix)
    encoded_filename = quote(filename)

    return Response(
        content=md_content.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": (
                f"attachment; filename=\"attic-salon-{suffix}.md\"; "
                f"filename*=UTF-8''{encoded_filename}"
            )
        },
    )
