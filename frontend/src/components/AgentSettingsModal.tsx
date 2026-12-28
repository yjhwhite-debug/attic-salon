import React, { useEffect, useState } from 'react'
import { Copy, KeyRound, Link2, RefreshCw, Save, X } from 'lucide-react'
import { api } from '../api'
import type {
  AgentConfig,
  AgentConfigUpdate,
  AgentMode,
  AgentProvider,
  BridgeInfo,
} from '../types'

interface AgentSettingsModalProps {
  agents: AgentConfig[]
  onClose: () => void
  onSaveAgent: (agentId: string, patch: AgentConfigUpdate) => Promise<void>
  onToast?: (msg: string) => void
}

interface DraftState {
  display_name: string
  role_title: string
  mode: AgentMode
  provider: AgentProvider
  model_name: string
  base_url: string
  api_key: string
  persona_prompt: string
  enabled: boolean
}

export const AgentSettingsModal: React.FC<AgentSettingsModalProps> = ({
  agents,
  onClose,
  onSaveAgent,
  onToast,
}) => {
  const [drafts, setDrafts] = useState<Record<string, DraftState>>(() => {
    const initial: Record<string, DraftState> = {}
    for (const a of agents) {
      initial[a.agent_id] = {
        display_name: a.display_name,
        role_title: a.role_title,
        mode: a.mode,
        provider: a.provider,
        model_name: a.model_name,
        base_url: a.base_url,
        api_key: '',
        persona_prompt: a.persona_prompt,
        enabled: a.enabled,
      }
    }
    return initial
  })
  const [bridgeInfo, setBridgeInfo] = useState<BridgeInfo | null>(null)
  const [rotating, setRotating] = useState(false)
  const [savingId, setSavingId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    void api
      .getBridgeInfo()
      .then(setBridgeInfo)
      .catch(() => {})
  }, [])

  const updateDraft = (agentId: string, patch: Partial<DraftState>) => {
    setDrafts((prev) => ({
      ...prev,
      [agentId]: { ...prev[agentId], ...patch },
    }))
  }

  const handleSave = async (agentId: string) => {
    const d = drafts[agentId]
    if (!d) return
    setSavingId(agentId)
    setError(null)
    try {
      const payload: AgentConfigUpdate = {
        display_name: d.display_name,
        role_title: d.role_title,
        mode: d.mode,
        provider: d.provider,
        model_name: d.model_name,
        base_url: d.base_url,
        persona_prompt: d.persona_prompt,
        enabled: d.enabled,
      }
      if (d.api_key.trim()) {
        payload.api_key = d.api_key.trim()
      }
      await onSaveAgent(agentId, payload)
      updateDraft(agentId, { api_key: '' })
    } catch (err) {
      setError(err instanceof Error ? err.message : '저장에 실패했습니다.')
    } finally {
      setSavingId(null)
    }
  }

  const origin = typeof window !== 'undefined' ? window.location.origin : ''
  const mcpUrl = bridgeInfo ? `${origin}${bridgeInfo.mcp_path}` : ''
  const pickleWebUrl = bridgeInfo
    ? `${origin}${bridgeInfo.pickle_web_path}?token=${encodeURIComponent(bridgeInfo.bridge_token)}`
    : ''

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="modal-agent-settings-title"
      onClick={onClose}
    >
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h2 id="modal-agent-settings-title" className="modal-title">
            에이전트 연동 및 모드 설정
          </h2>
          <button
            id="btn-close-settings"
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onClose}
            aria-label="설정 닫기"
          >
            <X size={16} />
          </button>
        </div>

        <div className="modal-body">
          <p
            style={{
              margin: 0,
              fontSize: '0.84rem',
              color: 'var(--ink-secondary)',
            }}
          >
            각 에이전트마다 <strong>API 자동</strong>,{' '}
            <strong>브릿지(앱 릴레이/MCP)</strong>, <strong>Mock 테스트</strong>{' '}
            모드를 자유롭게 전환할 수 있습니다. 저장된 API 키는 서버에만 보관되며
            화면으로 다시 노출되지 않습니다.
          </p>

          {error && <div className="error-banner">{error}</div>}

          {bridgeInfo && (
            <div className="agent-config-block" id="bridge-connection-card">
              <div className="agent-config-head">
                <div className="agent-pill-left">
                  <Link2 size={15} />
                  <strong>피클 외부 브릿지 · MCP 연결 정보</strong>
                </div>
                <button
                  id="btn-rotate-bridge-token"
                  type="button"
                  className="btn btn-sm"
                  disabled={rotating}
                  onClick={async () => {
                    setRotating(true)
                    try {
                      const next = await api.rotateBridgeToken()
                      setBridgeInfo(next)
                      onToast?.('브릿지 토큰을 새로 발급했습니다.')
                    } finally {
                      setRotating(false)
                    }
                  }}
                >
                  <RefreshCw size={12} />
                  토큰 재발급
                </button>
              </div>
              <div className="form-field">
                <label className="form-label">MCP 엔드포인트 (Streamable HTTP + Bearer 토큰)</label>
                <div style={{ display: 'flex', gap: 6 }}>
                  <input type="text" className="form-input" readOnly value={mcpUrl} />
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={async () => {
                      await navigator.clipboard.writeText(mcpUrl)
                      onToast?.('MCP 주소를 복사했습니다.')
                    }}
                  >
                    <Copy size={13} />
                  </button>
                </div>
              </div>
              <div className="form-field">
                <label className="form-label">브릿지 Bearer 토큰</label>
                <div style={{ display: 'flex', gap: 6 }}>
                  <input
                    type="text"
                    className="form-input"
                    style={{ fontFamily: 'var(--font-mono)', fontSize: '0.8rem' }}
                    readOnly
                    value={bridgeInfo.bridge_token}
                  />
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={async () => {
                      await navigator.clipboard.writeText(bridgeInfo.bridge_token)
                      onToast?.('브릿지 토큰을 복사했습니다.')
                    }}
                  >
                    <Copy size={13} />
                  </button>
                </div>
              </div>
              <div className="form-field" style={{ marginBottom: 0 }}>
                <label className="form-label">
                  피클 클라우드 브라우저 전용 URL (외부 도메인 연결 시 피클 앱에 전달)
                </label>
                <div style={{ display: 'flex', gap: 6 }}>
                  <input
                    type="text"
                    className="form-input"
                    style={{ fontFamily: 'var(--font-mono)', fontSize: '0.78rem' }}
                    readOnly
                    value={pickleWebUrl}
                  />
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={async () => {
                      await navigator.clipboard.writeText(pickleWebUrl)
                      onToast?.('피클 전용 웹 브릿지 URL을 복사했습니다.')
                    }}
                  >
                    <Copy size={13} />
                  </button>
                </div>
              </div>
            </div>
          )}

          {agents.map((agent) => {
            const d = drafts[agent.agent_id]
            if (!d) return null
            return (
              <div key={agent.agent_id} className="agent-config-block">
                <div className="agent-config-head">
                  <div className="agent-pill-left">
                    <span className={`agent-dot ${agent.agent_id}`} />
                    <strong>{agent.display_name}</strong>
                    <span style={{ fontSize: '0.78rem', color: 'var(--ink-muted)' }}>
                      ({agent.agent_id})
                    </span>
                    {agent.has_api_key && (
                      <span className="mode-tag api">
                        <KeyRound size={10} style={{ marginRight: 3 }} />
                        키 저장됨
                      </span>
                    )}
                  </div>
                  <label
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      fontSize: '0.8rem',
                      cursor: 'pointer',
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={d.enabled}
                      onChange={(e) =>
                        updateDraft(agent.agent_id, { enabled: e.target.checked })
                      }
                    />
                    토론 참여
                  </label>
                </div>

                <div className="agent-config-grid">
                  <div className="form-field">
                    <label className="form-label">동작 모드</label>
                    <select
                      id={`select-mode-${agent.agent_id}`}
                      className="form-select"
                      value={d.mode}
                      onChange={(e) =>
                        updateDraft(agent.agent_id, {
                          mode: e.target.value as AgentMode,
                        })
                      }
                    >
                      <option value="mock">mock (API 키 없이 무료 테스트)</option>
                      <option value="api">api (서버 자동 호출)</option>
                      <option value="bridge">bridge (폰 앱 릴레이 / MCP)</option>
                    </select>
                  </div>

                  <div className="form-field">
                    <label className="form-label">프로바이더</label>
                    <select
                      className="form-select"
                      value={d.provider}
                      onChange={(e) =>
                        updateDraft(agent.agent_id, {
                          provider: e.target.value as AgentProvider,
                        })
                      }
                    >
                      <option value="gemini">Google Gemini REST</option>
                      <option value="openai_compat">
                        OpenAI 호환 (Meta Muse / OpenRouter)
                      </option>
                      <option value="bridge">외부 브릿지 전용</option>
                    </select>
                  </div>

                  <div className="form-field">
                    <label className="form-label">모델명</label>
                    <input
                      type="text"
                      className="form-input"
                      placeholder={
                        agent.agent_id === 'gemini'
                          ? 'gemini-2.5-flash'
                          : 'muse-spark-1.1 또는 meta/muse-ember-1.1:free'
                      }
                      value={d.model_name}
                      onChange={(e) =>
                        updateDraft(agent.agent_id, { model_name: e.target.value })
                      }
                    />
                  </div>

                  <div className="form-field">
                    <label className="form-label">API Base URL</label>
                    <input
                      type="text"
                      className="form-input"
                      placeholder="https://api.meta.ai/v1"
                      value={d.base_url}
                      onChange={(e) =>
                        updateDraft(agent.agent_id, { base_url: e.target.value })
                      }
                    />
                  </div>
                </div>

                {agent.agent_id === 'muse' && (
                  <div
                    style={{
                      display: 'flex',
                      gap: 6,
                      flexWrap: 'wrap',
                      marginBottom: 10,
                    }}
                  >
                    <button
                      type="button"
                      className="sample-btn"
                      onClick={() =>
                        updateDraft('muse', {
                          provider: 'openai_compat',
                          base_url: 'https://api.meta.ai/v1',
                          model_name: 'muse-spark-1.1',
                        })
                      }
                    >
                      프리셋: Meta Model API
                    </button>
                    <button
                      type="button"
                      className="sample-btn"
                      onClick={() =>
                        updateDraft('muse', {
                          provider: 'openai_compat',
                          base_url: 'https://openrouter.ai/api/v1',
                          model_name: 'meta/muse-ember-1.1:free',
                        })
                      }
                    >
                      프리셋: OpenRouter 무료 Muse
                    </button>
                  </div>
                )}

                <div className="form-field">
                  <label className="form-label">
                    API 키 {agent.has_api_key ? '(변경할 때만 새 키 입력)' : '(선택)'}
                  </label>
                  <input
                    type="password"
                    className="form-input"
                    placeholder={
                      agent.has_api_key
                        ? '•••••••• (기존 키 유지)'
                        : '새 API 키 입력'
                    }
                    value={d.api_key}
                    onChange={(e) =>
                      updateDraft(agent.agent_id, { api_key: e.target.value })
                    }
                  />
                </div>

                <div className="form-field">
                  <label className="form-label">역할 및 페르소나 프롬프트</label>
                  <textarea
                    className="form-textarea"
                    style={{ minHeight: 68 }}
                    value={d.persona_prompt}
                    onChange={(e) =>
                      updateDraft(agent.agent_id, {
                        persona_prompt: e.target.value,
                      })
                    }
                  />
                </div>

                <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                  <button
                    id={`btn-save-agent-${agent.agent_id}`}
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={savingId === agent.agent_id}
                    onClick={() => handleSave(agent.agent_id)}
                  >
                    <Save size={13} />
                    {savingId === agent.agent_id ? '저장 중...' : '저장'}
                  </button>
                </div>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
