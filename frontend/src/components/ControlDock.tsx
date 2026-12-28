import React, { useState } from 'react'
import { Pause, Play, Send, Sparkles, Square } from 'lucide-react'
import type { RoomDetail } from '../types'

interface ControlDockProps {
  room: RoomDetail
  onPause: () => Promise<void>
  onResume: () => Promise<void>
  onSynthesizeNow: () => Promise<void>
  onStop: () => Promise<void>
  onInterject: (content: string) => Promise<void>
  onFollowUp: (content: string) => Promise<void>
}

export const ControlDock: React.FC<ControlDockProps> = ({
  room,
  onPause,
  onResume,
  onSynthesizeNow,
  onStop,
  onInterject,
  onFollowUp,
}) => {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)

  const isActive =
    room.status === 'running' ||
    room.status === 'waiting_for_bridge' ||
    room.status === 'synthesizing'
  const isPaused = room.status === 'paused'

  const budgetPct = Math.min(
    100,
    Math.round((room.used_tokens / Math.max(1, room.token_budget)) * 100),
  )

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!text.trim() || busy) return
    setBusy(true)
    try {
      if (isActive || isPaused) {
        await onInterject(text.trim())
      } else {
        await onFollowUp(text.trim())
      }
      setText('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="control-dock">
      <div className="control-dock-inner">
        <div className="guardrail-strip">
          <div className="budget-meter" title="세션 토큰 예산 사용량">
            <span>
              토큰 {room.used_tokens.toLocaleString()} /{' '}
              {room.token_budget.toLocaleString()}
            </span>
            <div className="budget-track">
              <div
                className={`budget-fill ${budgetPct >= 80 ? 'warn' : ''}`}
                style={{ width: `${budgetPct}%` }}
              />
            </div>
            <span>
              R{room.current_round}/{room.max_rounds}
            </span>
          </div>

          <div className="control-buttons">
            {isActive && (
              <button
                id="btn-pause-debate"
                type="button"
                className="btn btn-sm"
                onClick={onPause}
              >
                <Pause size={13} />
                일시정지
              </button>
            )}
            {isPaused && (
              <button
                id="btn-resume-debate"
                type="button"
                className="btn btn-primary btn-sm"
                onClick={onResume}
              >
                <Play size={13} />
                재개
              </button>
            )}
            {(isActive || isPaused) && (
              <>
                <button
                  id="btn-synthesize-now"
                  type="button"
                  className="btn btn-sm"
                  onClick={onSynthesizeNow}
                >
                  <Sparkles size={13} />
                  지금 결론 내기
                </button>
                <button
                  id="btn-stop-debate"
                  type="button"
                  className="btn btn-danger btn-sm"
                  onClick={onStop}
                >
                  <Square size={12} />
                  중단
                </button>
              </>
            )}
          </div>
        </div>

        <form className="composer-form" onSubmit={handleSubmit}>
          <textarea
            id="input-chat-message"
            className="composer-input"
            rows={1}
            placeholder={
              isActive || isPaused
                ? '토론 중간에 방장 개입 메시지를 넣으세요 (다음 턴에 즉시 반영)...'
                : '후속 질문이나 추가 조건을 입력해 새 라운드 토론을 이어가세요...'
            }
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                void handleSubmit(e)
              }
            }}
            disabled={busy}
          />
          <button
            id="btn-send-message"
            type="submit"
            className="btn btn-primary"
            disabled={busy || !text.trim()}
          >
            <Send size={15} />
            {isActive || isPaused ? '개입' : '후속 토론'}
          </button>
        </form>
      </div>
    </div>
  )
}
