import React, { useState } from 'react'
import { Check, Copy, Link2, Send, SkipForward } from 'lucide-react'
import type { BridgePendingState } from '../types'

interface PickleRelayPanelProps {
  pending: BridgePendingState
  agentDisplayName: string
  onSubmitReply: (agentId: string, content: string) => Promise<void>
  onSkip: (agentId: string) => Promise<void>
  onToast: (msg: string) => void
}

export const PickleRelayPanel: React.FC<PickleRelayPanelProps> = ({
  pending,
  agentDisplayName,
  onSubmitReply,
  onSkip,
  onToast,
}) => {
  const [replyText, setReplyText] = useState('')
  const [copied, setCopied] = useState(false)
  const [busy, setBusy] = useState(false)

  const handleCopyPrompt = async () => {
    try {
      await navigator.clipboard.writeText(pending.prompt_text)
      setCopied(true)
      onToast(`${agentDisplayName}용 프롬프트를 복사했습니다. 앱에 붙여넣어 답변을 받아오세요.`)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      onToast('프롬프트 복사에 실패했습니다.')
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!replyText.trim() || busy) return
    setBusy(true)
    try {
      await onSubmitReply(pending.agent_id, replyText.trim())
      setReplyText('')
    } finally {
      setBusy(false)
    }
  }

  const handleSkip = async () => {
    if (busy) return
    setBusy(true)
    try {
      await onSkip(pending.agent_id)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section
      id="pickle-bridge-panel"
      className="bridge-panel"
      aria-label="외부 에이전트 브릿지 응답 대기"
    >
      <div className="bridge-header">
        <div className="bridge-title">
          <Link2 size={16} />
          <span>
            {agentDisplayName} 응답 대기 중 (Round {pending.round_no})
          </span>
        </div>
        <button
          id="btn-copy-bridge-prompt"
          type="button"
          className="btn btn-sm"
          onClick={handleCopyPrompt}
        >
          {copied ? <Check size={14} /> : <Copy size={14} />}
          {agentDisplayName}용 프롬프트 복사
        </button>
      </div>

      <p className="bridge-hint">
        MCP/외부 브릿지 응답을 기다리고 있습니다. 폰의 {agentDisplayName} 앱을 쓰는
        경우 위 버튼으로 프롬프트를 복사해 물어본 뒤 답변을 아래에 붙여넣어 주세요.
        (자동 대기 제한: {pending.timeout_sec}초)
      </p>

      <details>
        <summary
          style={{
            fontSize: '0.78rem',
            cursor: 'pointer',
            color: 'var(--ink-secondary)',
            marginBottom: 6,
          }}
        >
          전달할 프롬프트 미리보기
        </summary>
        <div className="bridge-prompt-preview">{pending.prompt_text}</div>
      </details>

      <form onSubmit={handleSubmit}>
        <textarea
          id="textarea-bridge-reply"
          className="bridge-textarea"
          placeholder={`${agentDisplayName}의 답변을 여기에 붙여넣으세요...`}
          value={replyText}
          onChange={(e) => setReplyText(e.target.value)}
          disabled={busy}
        />
        <div className="bridge-footer" style={{ marginTop: 8 }}>
          <button
            id="btn-skip-bridge"
            type="button"
            className="btn btn-sm"
            onClick={handleSkip}
            disabled={busy}
          >
            <SkipForward size={14} />
            이번 턴 건너뛰기
          </button>
          <button
            id="btn-submit-bridge-reply"
            type="submit"
            className="btn btn-primary btn-sm"
            disabled={busy || !replyText.trim()}
          >
            <Send size={14} />
            답변 제출하고 계속
          </button>
        </div>
      </form>
    </section>
  )
}
