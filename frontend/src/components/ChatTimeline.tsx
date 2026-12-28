import React from 'react'
import type { AgentConfig, DebatePhase, MessageRecord, StreamingTurn } from '../types'
import { MarkdownView } from './MarkdownView'

interface ChatTimelineProps {
  messages: MessageRecord[]
  streamingTurn: StreamingTurn | null
  agentsById: Record<string, AgentConfig>
}

const PHASE_TEXT: Record<DebatePhase, string> = {
  user_query: '질의',
  user_interjection: '중간 개입',
  proposal: '초기 제안',
  critique: '상호 반박 · 보완',
  synthesis: '최종 종합',
  system: '안내',
}

function getInitial(agentId: string | null, displayName: string): string {
  if (displayName) return displayName.slice(0, 1)
  if (agentId === 'gemini') return '제'
  if (agentId === 'muse') return '뮤'
  if (agentId === 'pickle') return '피'
  return 'A'
}

export const ChatTimeline: React.FC<ChatTimelineProps> = ({
  messages,
  streamingTurn,
  agentsById,
}) => {
  let lastRound = -1
  let lastWasSynthesis = false

  return (
    <div className="timeline" role="log" aria-live="polite">
      {messages.map((msg) => {
        const showRoundDivider =
          msg.sender_type === 'agent' &&
          msg.phase !== 'synthesis' &&
          msg.round_no > 0 &&
          msg.round_no !== lastRound

        const showSynthesisDivider =
          msg.phase === 'synthesis' && !lastWasSynthesis

        if (showRoundDivider) {
          lastRound = msg.round_no
        }
        if (msg.phase === 'synthesis') {
          lastWasSynthesis = true
        }

        const agent = msg.agent_id ? agentsById[msg.agent_id] : undefined
        const agentClass = msg.agent_id || 'gemini'
        const displayName = agent?.display_name ?? msg.agent_id ?? 'AI'

        return (
          <React.Fragment key={msg.id}>
            {showRoundDivider && (
              <div className="round-divider">
                Round {msg.round_no} ·{' '}
                {msg.round_no === 1 ? '초기 제안' : '상호 반박 및 보완'}
              </div>
            )}
            {showSynthesisDivider && (
              <div className="round-divider">Final · 최종 합의안 종합</div>
            )}

            {msg.sender_type === 'system' ? (
              <div className="msg-row system">
                <div className="system-pill">{msg.content}</div>
              </div>
            ) : msg.sender_type === 'user' ? (
              <div className="msg-row user">
                <div
                  className={`msg-card ${
                    msg.phase === 'user_interjection'
                      ? 'interjection-bubble'
                      : 'user-bubble'
                  }`}
                >
                  <div className="msg-header">
                    <span className="msg-speaker">
                      {msg.phase === 'user_interjection'
                        ? '방장 중간 개입'
                        : '사용자 질의'}
                    </span>
                    <span className="msg-meta">
                      {msg.round_no > 0 ? `R${msg.round_no}` : '시작'}
                    </span>
                  </div>
                  <div className="msg-content">
                    <MarkdownView content={msg.content} />
                  </div>
                </div>
              </div>
            ) : (
              <div className="msg-row agent">
                <div className={`agent-avatar ${agentClass}`} aria-hidden="true">
                  {getInitial(msg.agent_id, displayName)}
                </div>
                <div className="msg-card">
                  <div className="msg-header">
                    <div className={`msg-speaker ${agentClass}`}>
                      <span>{displayName}</span>
                      <span className="phase-label">
                        {PHASE_TEXT[msg.phase]}
                      </span>
                    </div>
                    {(msg.input_tokens > 0 || msg.output_tokens > 0) && (
                      <span className="msg-meta">
                        {(msg.input_tokens + msg.output_tokens).toLocaleString()} tok
                      </span>
                    )}
                  </div>
                  <div className="msg-content">
                    <MarkdownView content={msg.content} />
                  </div>
                </div>
              </div>
            )}
          </React.Fragment>
        )
      })}

      {streamingTurn && (
        <div className="msg-row agent">
          <div
            className={`agent-avatar ${streamingTurn.agent_id}`}
            aria-hidden="true"
          >
            {getInitial(streamingTurn.agent_id, streamingTurn.display_name)}
          </div>
          <div className="msg-card">
            <div className="msg-header">
              <div className={`msg-speaker ${streamingTurn.agent_id}`}>
                <span>{streamingTurn.display_name}</span>
                <span className="phase-label">
                  {PHASE_TEXT[streamingTurn.phase]} · 작성 중
                </span>
              </div>
              <span className="msg-meta">R{streamingTurn.round_no}</span>
            </div>
            <div className="msg-content">
              {streamingTurn.content ? (
                <>
                  <MarkdownView content={streamingTurn.content} />
                  <span className="stream-cursor" aria-hidden="true" />
                </>
              ) : (
                <span style={{ color: 'var(--ink-muted)' }}>
                  응답을 생성하고 있습니다
                  <span className="stream-cursor" aria-hidden="true" />
                </span>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
