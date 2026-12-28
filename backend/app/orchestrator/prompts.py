from __future__ import annotations

from app.db import AgentConfigInternal
from app.models import DebatePhase, MessageRecord, RoomSummary


def format_history(messages: list[MessageRecord], max_chars: int = 14000) -> str:
    """Format conversation history cleanly while bounding context size."""
    lines: list[str] = []
    for msg in messages:
        if msg.sender_type == "user":
            label = "사용자(질의)" if msg.phase == DebatePhase.USER_QUERY else "사용자(중간 개입)"
        elif msg.sender_type == "system":
            label = "시스템"
        else:
            label = f"에이전트:{msg.agent_id} (Round {msg.round_no}, {msg.phase.value})"
        lines.append(f"[{label}]\n{msg.content}")

    joined = "\n\n---\n\n".join(lines)
    if len(joined) <= max_chars:
        return joined
    # Keep the beginning (original query) and the most recent turns.
    head = joined[:3000]
    tail = joined[-(max_chars - 3100) :]
    return f"{head}\n\n... (중간 대화 일부 축약) ...\n\n{tail}"


def _format_context_extras(
    attachments: list[dict] | None, workspace_files: list[dict] | None
) -> str:
    sections: list[str] = []
    if attachments:
        att_lines: list[str] = ["=== 첨부 자료 ==="]
        for att in attachments:
            if str(att.get("mime_type", "")).startswith("image/"):
                att_lines.append(f"- [이미지] {att['filename']} (멀티모달 첨부됨)")
            else:
                text = (att.get("extracted_text") or "").strip()
                excerpt = text[:3500] + ("..." if len(text) > 3500 else "")
                att_lines.append(f"- [문서] {att['filename']}\n{excerpt}")
        sections.append("\n".join(att_lines))

    if workspace_files:
        ws_lines: list[str] = ["=== 공용 작업공간 최신 파일 ==="]
        for wf in workspace_files:
            body = str(wf.get("content", ""))
            excerpt = body[:2500] + ("..." if len(body) > 2500 else "")
            ws_lines.append(
                f"- {wf['filename']} (v{wf['version']}, 작성: {wf['author_agent']})\n{excerpt}"
            )
        sections.append("\n".join(ws_lines))

    return ("\n\n".join(sections) + "\n\n") if sections else ""


def build_turn_prompts(
    *,
    agent: AgentConfigInternal,
    room: RoomSummary,
    history: list[MessageRecord],
    round_no: int,
    phase: DebatePhase,
    attachments: list[dict] | None = None,
    workspace_files: list[dict] | None = None,
) -> tuple[str, str]:
    """Return (system_prompt, user_prompt) for a single debate turn."""
    transcript = format_history(history)
    extras = _format_context_extras(attachments, workspace_files)
    workspace_hint = (
        "\n필요 시 공용 작업공간 문서나 코드 초안을 저장하려면 "
        "` ```workspace:파일명.md ` 블록으로 작성할 수 있습니다."
    )

    if phase == DebatePhase.SYNTHESIS:
        system_prompt = (
            f"{agent.persona_prompt}\n\n"
            "지금은 토론의 최종 종합 단계입니다. 세 에이전트(제미나이, 뮤즈, 피클)의 모든 발언과 "
            "사용자의 중간 개입, 첨부 자료, 공용 작업공간을 공정하게 통합해 **하나의 명확한 최종 결과값**을 작성하세요.\n"
            "반드시 아래 마크다운 구조를 따르세요:\n"
            "## 최종 합의 결론\n"
            "### 1. 핵심 결론\n"
            "### 2. 권장 실행안\n"
            "### 3. 에이전트 합의점 vs 남은 트레이드오프\n"
            "답변은 한국어로 간결하고 실행 가능하게 작성하세요."
        )
        user_prompt = (
            f"원본 질의: {room.topic}\n\n"
            f"{extras}"
            f"=== 전체 토론 기록 ===\n{transcript}\n\n"
            "위 토론을 종합하여 최종 결과값을 작성해 주세요."
        )
        return system_prompt, user_prompt

    if phase == DebatePhase.PROPOSAL:
        system_prompt = (
            f"{agent.persona_prompt}\n\n"
            "지금은 Round 1(초기 제안)입니다. 당신의 역할 관점에서 사용자의 질의에 대한 핵심 분석과 "
            "구체적 제안을 한국어로 300~500자 내외로 명확하게 제시하세요. 불필요한 인사말은 생략하세요."
            f"{workspace_hint}"
        )
        user_prompt = (
            f"원본 질의: {room.topic}\n\n"
            f"{extras}"
            f"=== 현재까지의 기록 ===\n{transcript}\n\n"
            f"Round {round_no} 초기 의견을 제시해 주세요."
        )
        return system_prompt, user_prompt

    # DebatePhase.CRITIQUE
    system_prompt = (
        f"{agent.persona_prompt}\n\n"
        f"지금은 Round {round_no}(상호 반박 및 보완)입니다.\n"
        "규칙:\n"
        "1. 다른 에이전트의 발언에 단순 동의만 하지 마세요.\n"
        "2. 직전 발언 중 약점·누락된 전제·현실적 제약을 최소 1가지 이상 구체적으로 지적하세요.\n"
        "3. 그 약점을 해결할 개선안이나 절충안을 한국어로 300~500자 내외로 제시하세요.\n"
        "4. 사용자의 중간 개입 메시지가 있다면 최우선으로 반영하세요."
        f"{workspace_hint}"
    )
    user_prompt = (
        f"원본 질의: {room.topic}\n\n"
        f"{extras}"
        f"=== 지금까지의 토론 기록 ===\n{transcript}\n\n"
        f"다른 에이전트들의 의견을 검토하고 Round {round_no} 반박·보완 의견을 제시해 주세요."
    )
    return system_prompt, user_prompt
