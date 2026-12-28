import React, { useState } from 'react'
import { ArrowRight } from 'lucide-react'
import type { AgentConfig, RoomCreateInput } from '../types'

interface NewDebateComposerProps {
  agents: AgentConfig[]
  onCreate: (payload: RoomCreateInput) => Promise<void>
}

const SAMPLE_TOPICS = [
  '시놀로지 DS216+II NAS의 전기요금과 HDD 수명을 모두 지키는 최적 백업·절전 전략을 설계해 줘.',
  '초등학생 아이와 함께 가는 1박 2일 강원도 가족 여행 코스를 예산 40만 원 이내로 짜 줘.',
  '1인 개발자가 사이드 프로젝트 MVP를 2주 안에 출시할 때 가장 효율적인 기술 스택과 마케팅 순서를 토론해 줘.',
]

export const NewDebateComposer: React.FC<NewDebateComposerProps> = ({
  agents,
  onCreate,
}) => {
  const [title, setTitle] = useState('')
  const [topic, setTopic] = useState('')
  const [maxRounds, setMaxRounds] = useState(2)
  const [synthesizer, setSynthesizer] = useState('gemini')
  const [tokenBudget, setTokenBudget] = useState(50000)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!topic.trim() || submitting) return
    setSubmitting(true)
    setError(null)
    try {
      await onCreate({
        title: title.trim() || undefined,
        topic: topic.trim(),
        max_rounds: maxRounds,
        synthesizer_agent: synthesizer,
        token_budget: tokenBudget,
        auto_start: true,
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : '토론방 생성에 실패했습니다.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="empty-stage">
      <div className="welcome-card">
        <h2 className="welcome-heading">다락방 토론 시작하기</h2>
        <p className="welcome-desc">
          제미나이·뮤즈·피클 세 에이전트가 각자의 관점으로 초기 제안을 내고,
          서로의 약점을 반박·보완한 뒤 하나의 최종 합의안을 정리해 드립니다.
        </p>

        <div className="prompt-samples" aria-label="예시 주제">
          {SAMPLE_TOPICS.map((sample, idx) => (
            <button
              key={idx}
              type="button"
              className="sample-btn"
              onClick={() => setTopic(sample)}
            >
              예시 {idx + 1}: {sample.slice(0, 26)}...
            </button>
          ))}
        </div>

        <form onSubmit={handleSubmit}>
          <div className="form-field">
            <label className="form-label" htmlFor="input-debate-topic">
              토론 주제 / 질의
            </label>
            <textarea
              id="input-debate-topic"
              className="form-textarea"
              placeholder="세 에이전트가 함께 검토하고 결론을 내려주길 원하는 질문이나 고민을 입력하세요..."
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              required
            />
          </div>

          <div className="form-field">
            <label className="form-label" htmlFor="input-debate-title">
              토론방 제목 (선택 — 비워두면 질의에서 자동 생성)
            </label>
            <input
              id="input-debate-title"
              type="text"
              className="form-input"
              placeholder="예: 시놀로지 NAS 백업 전략 회의"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>

          <div className="form-row-grid">
            <div className="form-field" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="select-max-rounds">
                토론 라운드 수
              </label>
              <select
                id="select-max-rounds"
                className="form-select"
                value={maxRounds}
                onChange={(e) => setMaxRounds(Number(e.target.value))}
              >
                <option value={1}>1라운드 (바로 종합)</option>
                <option value={2}>2라운드 (제안·검증)</option>
                <option value={3}>3라운드 (심화 반박)</option>
                <option value={4}>4라운드</option>
                <option value={5}>5라운드 (최대)</option>
              </select>
            </div>

            <div className="form-field" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="select-synthesizer">
                최종 결론 정리 담당
              </label>
              <select
                id="select-synthesizer"
                className="form-select"
                value={synthesizer}
                onChange={(e) => setSynthesizer(e.target.value)}
              >
                {agents.map((a) => (
                  <option key={a.agent_id} value={a.agent_id}>
                    {a.display_name} ({a.mode})
                  </option>
                ))}
              </select>
            </div>

            <div className="form-field" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="input-token-budget">
                토큰 예산 상한
              </label>
              <input
                id="input-token-budget"
                type="number"
                className="form-input"
                min={1000}
                max={500000}
                step={1000}
                value={tokenBudget}
                onChange={(e) => setTokenBudget(Number(e.target.value))}
              />
            </div>
          </div>

          {error && (
            <div className="error-banner" style={{ marginBottom: 14 }}>
              {error}
            </div>
          )}

          <button
            id="btn-start-debate"
            type="submit"
            className="btn btn-primary btn-full"
            disabled={submitting || !topic.trim()}
          >
            {submitting ? '토론방 여는 중...' : '세 에이전트 토론 시작'}
            <ArrowRight size={16} />
          </button>
        </form>
      </div>
    </div>
  )
}
