from __future__ import annotations

import asyncio

from app.agents.base import (
    AgentAdapter,
    AgentRequest,
    AgentResponse,
    StreamCallback,
    estimate_tokens,
)
from app.models import DebatePhase


class MockAdapter(AgentAdapter):
    """Deterministic, realistic Korean mock adapter for zero-cost testing."""

    def __init__(self, chunk_delay_sec: float = 0.01) -> None:
        self._chunk_delay_sec = chunk_delay_sec

    async def generate(
        self,
        request: AgentRequest,
        on_chunk: StreamCallback | None = None,
    ) -> AgentResponse:
        topic_preview = _extract_topic_preview(request.user_prompt)
        text = _build_mock_reply(request.agent_id, request.phase, request.round_no, topic_preview)

        if on_chunk is not None:
            chunk_size = 24
            for i in range(0, len(text), chunk_size):
                await on_chunk(text[i : i + chunk_size])
                if self._chunk_delay_sec > 0:
                    await asyncio.sleep(self._chunk_delay_sec)

        in_tokens = estimate_tokens(request.system_prompt + request.user_prompt)
        out_tokens = estimate_tokens(text)
        return AgentResponse(
            content=text,
            model_name=f"mock-{request.agent_id}",
            input_tokens=in_tokens,
            output_tokens=out_tokens,
        )


def _extract_topic_preview(user_prompt: str) -> str:
    for line in user_prompt.splitlines():
        clean = line.strip()
        if clean.startswith("원본 질의:"):
            val = clean.removeprefix("원본 질의:").strip()
            return val[:60] + ("..." if len(val) > 60 else "")
    return user_prompt.strip()[:60]


def _build_mock_reply(
    agent_id: str, phase: DebatePhase, round_no: int, topic: str
) -> str:
    if phase == DebatePhase.SYNTHESIS:
        return (
            f"## 최종 합의 결론\n\n"
            f"**주제**: {topic}\n\n"
            f"### 1. 핵심 결론\n"
            f"- 세 에이전트(제미나이·뮤즈·피클)의 검토 결과, **단계적 실행 + 명확한 안전장치**를 결합한 절충안이 가장 효율적입니다.\n\n"
            f"### 2. 권장 실행안\n"
            f"1. **구조 설계 (제미나이 반영)**: 핵심 목표와 측정 지표를 먼저 고정합니다.\n"
            f"2. **대안·예외 대응 (뮤즈 반영)**: 실패 시나리오에 대비한 폴백 경로를 미리 마련합니다.\n"
            f"3. **현실 최적화 (피클 반영)**: 초기 비용과 유지보수 수고를 최소화하는 최소 기능부터 시작합니다.\n\n"
            f"### 3. 남은 트레이드오프\n"
            f"- 완전 자동화 편의성과 초기 설정 복잡도 사이에 균형이 필요하므로, 1단계 검증 후 확장하는 것을 권장합니다."
        )

    if phase == DebatePhase.PROPOSAL:
        if agent_id == "gemini":
            return (
                f"[제미나이 · Round {round_no} 초기 분석]\n"
                f"'{topic}' 주제를 구조적으로 나누면 (1) 목표 정의, (2) 제약 조건 점검, (3) 검증 기준 수립이 우선입니다. "
                f"가장 리스크가 낮은 표준 접근법으로 뼈대를 세운 뒤 수치로 검증하는 전략을 제안합니다."
            )
        if agent_id == "muse":
            return (
                f"[뮤즈 · Round {round_no} 대안 제안]\n"
                f"'{topic}'에 대해 기존 방식만 따르기보다 전제를 한 번 뒤집어 볼 필요가 있습니다. "
                f"사용자가 예상하지 못한 엣지케이스를 먼저 가정하고, 유연하게 전환 가능한 모듈형 대안을 제안합니다."
            )
        return (
            f"[피클 · Round {round_no} 실행 관점]\n"
            f"'{topic}'을 실제 일상/운영에 적용해 보면 설정이 복잡하면 금방 안 쓰게 됩니다. "
            f"초기 진입 장벽을 낮추고 5분 안에 체감 효과를 볼 수 있는 실용 체크리스트 중심 접근을 추천합니다."
        )

    # CRITIQUE round
    if agent_id == "gemini":
        return (
            f"[제미나이 · Round {round_no} 상호 검증]\n"
            f"뮤즈의 모듈형 대안은 확장성이 좋지만 초기 복잡도가 높아질 우려가 있고, "
            f"피클의 실용 접근은 빠르지만 예외 상황 기준이 더 명확해야 합니다. "
            f"핵심 인터페이스는 단순하게 고정하되 실패 시 폴백 규칙만 명문화하는 보완안을 제시합니다."
        )
    if agent_id == "muse":
        return (
            f"[뮤즈 · Round {round_no} 반론 및 보완]\n"
            f"제미나이의 표준 접근은 안정적이지만 변화가 빠른 조건에서 경직될 수 있습니다. "
            f"피클이 지적한 유지보수 부담을 줄이려면, 설정 변경만으로 동작 모드를 전환할 수 있는 경량 구조가 타협점이 됩니다."
        )
    return (
        f"[피클 · Round {round_no} 현실 점검]\n"
        f"제미나이의 폴백 규칙과 뮤즈의 모드 전환 아이디어가 합쳐지면 실사용성이 크게 올라갑니다. "
        f"다만 사용자가 중간에 개입하거나 멈출 수 있는 안전장치를 기본값으로 켜 두는 조건을 추가하자고 제안합니다."
    )
