import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Download, Menu, PanelRightClose, PanelRightOpen } from 'lucide-react'
import { api, openRoomStream } from './api'
import { AgentSettingsModal } from './components/AgentSettingsModal'
import { ChatTimeline } from './components/ChatTimeline'
import { ControlDock } from './components/ControlDock'
import { FinalResultCard } from './components/FinalResultCard'
import { LoginScreen } from './components/LoginScreen'
import { NewDebateComposer } from './components/NewDebateComposer'
import { PickleRelayPanel } from './components/PickleRelayPanel'
import { Sidebar } from './components/Sidebar'
import { WorkspacePanel } from './components/WorkspacePanel'
import type {
  AgentConfig,
  AgentConfigUpdate,
  AttachmentRecord,
  HealthInfo,
  RoomCreateInput,
  RoomDetail,
  RoomStatus,
  RoomSummary,
  StreamingTurn,
  WorkspaceFileRecord,
} from './types'

const STATUS_LABEL: Record<RoomStatus, string> = {
  idle: '대기',
  running: '토론 진행 중',
  waiting_for_bridge: '피클 응답 대기',
  paused: '일시정지',
  synthesizing: '최종 결론 작성 중',
  done: '결론 완료',
  error: '오류',
}

export default function App() {
  const [authChecked, setAuthChecked] = useState(false)
  const [authEnabled, setAuthEnabled] = useState(false)
  const [authenticated, setAuthenticated] = useState(true)
  const [health, setHealth] = useState<HealthInfo | null>(null)
  const [agents, setAgents] = useState<AgentConfig[]>([])
  const [rooms, setRooms] = useState<RoomSummary[]>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedRoomId, setSelectedRoomId] = useState<string | null>(null)
  const [activeRoom, setActiveRoom] = useState<RoomDetail | null>(null)
  const [attachments, setAttachments] = useState<AttachmentRecord[]>([])
  const [workspaceFiles, setWorkspaceFiles] = useState<WorkspaceFileRecord[]>([])
  const [streamingTurn, setStreamingTurn] = useState<StreamingTurn | null>(null)
  const [showSettings, setShowSettings] = useState(false)
  const [showInspector, setShowInspector] = useState(true)
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)

  const scrollRef = useRef<HTMLDivElement | null>(null)
  const toastTimer = useRef<number | null>(null)

  const showToast = useCallback((msg: string) => {
    setToast(msg)
    if (toastTimer.current) window.clearTimeout(toastTimer.current)
    toastTimer.current = window.setTimeout(() => setToast(null), 2600)
  }, [])

  const agentsById = useMemo(() => {
    const map: Record<string, AgentConfig> = {}
    for (const a of agents) map[a.agent_id] = a
    return map
  }, [agents])

  const loadBootstrap = useCallback(async () => {
    try {
      const [h, a, r] = await Promise.all([
        api.health(),
        api.listAgents(),
        api.listRooms(),
      ])
      setHealth(h)
      setAgents(a)
      setRooms(r)
      setErrorMsg(null)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '서버에 연결할 수 없습니다.')
    }
  }, [])

  useEffect(() => {
    void api
      .authStatus()
      .then((st) => {
        setAuthEnabled(st.auth_enabled)
        setAuthenticated(st.authenticated)
        setAuthChecked(true)
        if (!st.auth_enabled || st.authenticated) {
          void loadBootstrap()
        }
      })
      .catch(() => {
        setAuthChecked(true)
        void loadBootstrap()
      })
  }, [loadBootstrap])

  // Debounced FTS5 room search
  useEffect(() => {
    if (!authChecked || (authEnabled && !authenticated)) return
    const timer = window.setTimeout(() => {
      void api
        .listRooms(searchQuery)
        .then(setRooms)
        .catch(() => {})
    }, 180)
    return () => window.clearTimeout(timer)
  }, [searchQuery, authChecked, authEnabled, authenticated])

  const refreshRooms = useCallback(async () => {
    try {
      const list = await api.listRooms(searchQuery)
      setRooms(list)
    } catch {
      // ignore transient error
    }
  }, [searchQuery])

  const loadRoomDetail = useCallback(async (roomId: string) => {
    try {
      const [detail, atts, ws] = await Promise.all([
        api.getRoom(roomId),
        api.listAttachments(roomId),
        api.listWorkspace(roomId),
      ])
      setActiveRoom(detail)
      setAttachments(atts)
      setWorkspaceFiles(ws)
      setErrorMsg(null)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '토론방을 불러오지 못했습니다.')
    }
  }, [])

  const upsertLocalWorkspace = useCallback((wf: WorkspaceFileRecord) => {
    setWorkspaceFiles((prev) => {
      const rest = prev.filter((f) => f.filename !== wf.filename)
      return [wf, ...rest]
    })
  }, [])

  // Subscribe to SSE whenever selectedRoomId changes
  useEffect(() => {
    if (!selectedRoomId) {
      setActiveRoom(null)
      setAttachments([])
      setWorkspaceFiles([])
      setStreamingTurn(null)
      return
    }

    setStreamingTurn(null)
    void loadRoomDetail(selectedRoomId)

    const closeStream = openRoomStream(selectedRoomId, {
      onRoomStatus: (data) => {
        setActiveRoom((prev) =>
          prev && prev.id === selectedRoomId
            ? {
                ...prev,
                status: data.status,
                current_round: data.current_round ?? prev.current_round,
                max_rounds: data.max_rounds ?? prev.max_rounds,
                used_tokens: data.used_tokens ?? prev.used_tokens,
                token_budget: data.token_budget ?? prev.token_budget,
                pending_bridge:
                  data.status === 'waiting_for_bridge'
                    ? prev.pending_bridge
                    : null,
              }
            : prev,
        )
        void refreshRooms()
      },
      onRoundStart: (data) => {
        setActiveRoom((prev) =>
          prev && prev.id === selectedRoomId
            ? { ...prev, current_round: data.round_no }
            : prev,
        )
      },
      onTurnStart: (data) => {
        setStreamingTurn({
          agent_id: data.agent_id,
          display_name: data.display_name,
          round_no: data.round_no,
          phase: data.phase,
          content: '',
        })
      },
      onMessageChunk: (data) => {
        setStreamingTurn((prev) => {
          if (
            prev &&
            prev.agent_id === data.agent_id &&
            prev.round_no === data.round_no &&
            prev.phase === data.phase
          ) {
            return { ...prev, content: prev.content + data.delta }
          }
          return {
            agent_id: data.agent_id,
            display_name: agentsById[data.agent_id]?.display_name ?? data.agent_id,
            round_no: data.round_no,
            phase: data.phase,
            content: data.delta,
          }
        })
      },
      onMessageComplete: (msg) => {
        setStreamingTurn(null)
        setActiveRoom((prev) => {
          if (!prev || prev.id !== selectedRoomId) return prev
          const exists = prev.messages.some((m) => m.id === msg.id)
          const addedTokens = exists ? 0 : msg.input_tokens + msg.output_tokens
          return {
            ...prev,
            used_tokens: prev.used_tokens + addedTokens,
            messages: exists ? prev.messages : [...prev.messages, msg],
          }
        })
      },
      onBridgeWaiting: (pending) => {
        setStreamingTurn(null)
        setActiveRoom((prev) =>
          prev && prev.id === selectedRoomId
            ? { ...prev, status: 'waiting_for_bridge', pending_bridge: pending }
            : prev,
        )
      },
      onWorkspaceUpdated: (wf) => {
        upsertLocalWorkspace(wf)
        showToast(`작업공간 '${wf.filename}' v${wf.version} 업데이트`)
      },
      onFinalResult: (data) => {
        setStreamingTurn(null)
        setActiveRoom((prev) =>
          prev && prev.id === selectedRoomId
            ? { ...prev, final_result_md: data.final_result_md, status: 'done' }
            : prev,
        )
        void refreshRooms()
        showToast('최종 합의 결과값이 정리되었습니다.')
      },
      onBudgetExceeded: () => {
        showToast('토큰 예산 한도에 도달해 토론이 일시정지되었습니다.')
      },
      onErrorEvent: (data) => {
        setStreamingTurn(null)
        setErrorMsg(data.message)
      },
    })

    return () => {
      closeStream()
    }
  }, [
    selectedRoomId,
    loadRoomDetail,
    refreshRooms,
    upsertLocalWorkspace,
    agentsById,
    showToast,
  ])

  // Auto-scroll gently as new messages stream in
  useEffect(() => {
    const el = scrollRef.current
    if (!el) return
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight
    if (distanceFromBottom < 220) {
      el.scrollTop = el.scrollHeight
    }
  }, [activeRoom?.messages.length, streamingTurn?.content, activeRoom?.pending_bridge])

  const handleCreateRoom = async (payload: RoomCreateInput) => {
    const created = await api.createRoom(payload)
    setSelectedRoomId(created.id)
    setActiveRoom(created)
    await refreshRooms()
  }

  const handleDeleteRoom = async (roomId: string) => {
    await api.deleteRoom(roomId)
    if (selectedRoomId === roomId) {
      setSelectedRoomId(null)
      setActiveRoom(null)
    }
    await refreshRooms()
    showToast('토론방을 삭제했습니다.')
  }

  const handleSaveAgent = async (agentId: string, patch: AgentConfigUpdate) => {
    const updated = await api.updateAgent(agentId, patch)
    setAgents((prev) =>
      prev.map((a) => (a.agent_id === agentId ? updated : a)),
    )
    showToast(`${updated.display_name} 설정을 저장했습니다.`)
  }

  const synthesizerLabel = activeRoom
    ? agentsById[activeRoom.synthesizer_agent]?.display_name ??
      activeRoom.synthesizer_agent
    : ''

  const handleLogout = async () => {
    await api.logout()
    setAuthenticated(false)
    setSelectedRoomId(null)
    setActiveRoom(null)
    setRooms([])
  }

  if (!authChecked) {
    return null
  }

  if (authEnabled && !authenticated) {
    return (
      <LoginScreen
        onSuccess={() => {
          setAuthenticated(true)
          void loadBootstrap()
        }}
      />
    )
  }

  return (
    <div className={`salon-shell ${activeRoom && showInspector ? 'with-inspector' : ''}`}>
      <Sidebar
        rooms={rooms}
        selectedRoomId={selectedRoomId}
        searchQuery={searchQuery}
        agents={agents}
        health={health}
        authEnabled={authEnabled}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
        onSearchChange={setSearchQuery}
        onSelectRoom={setSelectedRoomId}
        onNewRoom={() => setSelectedRoomId(null)}
        onDeleteRoom={handleDeleteRoom}
        onOpenSettings={() => setShowSettings(true)}
        onLogout={() => void handleLogout()}
      />

      <main className="main-stage">
        <header className="stage-header">
          <div className="stage-header-left">
            <button
              type="button"
              className="btn btn-ghost btn-sm mobile-menu-btn"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="메뉴 열기"
            >
              <Menu size={18} />
            </button>
            <h2 className="room-heading">
              {activeRoom ? activeRoom.title : '새 다락방 토론'}
            </h2>
          </div>

          <div className="stage-header-right">
            {activeRoom && (
              <>
                <span className={`status-chip ${activeRoom.status}`}>
                  {(activeRoom.status === 'running' ||
                    activeRoom.status === 'synthesizing' ||
                    activeRoom.status === 'waiting_for_bridge') && (
                    <span className="pulse-dot" />
                  )}
                  {STATUS_LABEL[activeRoom.status]}
                </span>
                <a
                  className="btn btn-sm"
                  href={api.exportUrl(activeRoom.id, 'full')}
                  download
                  title="전체 회의록 마크다운 다운로드"
                >
                  <Download size={14} />
                  내보내기
                </a>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setShowInspector((v) => !v)}
                  title={showInspector ? '정보 패널 접기' : '정보 패널 열기'}
                  aria-label="정보 패널 전환"
                >
                  {showInspector ? (
                    <PanelRightClose size={16} />
                  ) : (
                    <PanelRightOpen size={16} />
                  )}
                </button>
              </>
            )}
          </div>
        </header>

        {errorMsg && (
          <div style={{ padding: '10px 22px 0' }}>
            <div className="error-banner">{errorMsg}</div>
          </div>
        )}

        {!activeRoom ? (
          <NewDebateComposer agents={agents} onCreate={handleCreateRoom} />
        ) : (
          <>
            <div className="stage-scroll" ref={scrollRef}>
              <div className="stage-container">
                {activeRoom.final_result_md && (
                  <FinalResultCard
                    roomId={activeRoom.id}
                    synthesizerLabel={synthesizerLabel}
                    content={activeRoom.final_result_md}
                    onToast={showToast}
                  />
                )}

                {activeRoom.pending_bridge && (
                  <PickleRelayPanel
                    pending={activeRoom.pending_bridge}
                    agentDisplayName={
                      agentsById[activeRoom.pending_bridge.agent_id]
                        ?.display_name ?? activeRoom.pending_bridge.agent_id
                    }
                    onSubmitReply={async (agentId, content) => {
                      await api.submitBridgeReply(activeRoom.id, agentId, content)
                      showToast('브릿지 답변을 제출했습니다.')
                    }}
                    onSkip={async (agentId) => {
                      await api.skipBridge(activeRoom.id, agentId)
                      showToast('이번 브릿지 턴을 건너뛰었습니다.')
                    }}
                    onToast={showToast}
                  />
                )}

                <ChatTimeline
                  messages={activeRoom.messages}
                  streamingTurn={streamingTurn}
                  agentsById={agentsById}
                />
              </div>
            </div>

            <ControlDock
              room={activeRoom}
              onPause={async () => {
                await api.pauseRoom(activeRoom.id)
                showToast('토론을 일시정지했습니다.')
              }}
              onResume={async () => {
                await api.resumeRoom(activeRoom.id)
                showToast('토론을 재개했습니다.')
              }}
              onSynthesizeNow={async () => {
                await api.synthesizeNow(activeRoom.id)
                showToast('최종 결론 정리를 시작합니다.')
              }}
              onStop={async () => {
                await api.stopRoom(activeRoom.id)
                showToast('토론을 중단했습니다.')
              }}
              onInterject={async (content) => {
                await api.interject(activeRoom.id, content)
                showToast('중간 개입 메시지를 반영했습니다.')
              }}
              onFollowUp={async (content) => {
                await api.followUp(activeRoom.id, content, 1)
                await loadRoomDetail(activeRoom.id)
                showToast('후속 토론 라운드를 시작했습니다.')
              }}
            />
          </>
        )}
      </main>

      {activeRoom && showInspector && (
        <aside className="inspector-panel" aria-label="토론 정보 및 작업공간">
          <div className="inspector-section">
            <h3 className="inspector-title">토론 가드레일</h3>
            <div className="kv-row">
              <span>진행 라운드</span>
              <span className="kv-val">
                {activeRoom.current_round} / {activeRoom.max_rounds}
              </span>
            </div>
            <div className="kv-row">
              <span>누적 토큰</span>
              <span className="kv-val">
                {activeRoom.used_tokens.toLocaleString()}
              </span>
            </div>
            <div className="kv-row">
              <span>토큰 예산</span>
              <span className="kv-val">
                {activeRoom.token_budget.toLocaleString()}
              </span>
            </div>
            <div className="kv-row">
              <span>최종 종합 담당</span>
              <span className="kv-val">{synthesizerLabel}</span>
            </div>
          </div>

          <WorkspacePanel
            roomId={activeRoom.id}
            attachments={attachments}
            workspaceFiles={workspaceFiles}
            onUploaded={(att) => setAttachments((prev) => [...prev, att])}
            onDeletedAttachment={(attId) =>
              setAttachments((prev) => prev.filter((a) => a.id !== attId))
            }
            onSavedWorkspace={upsertLocalWorkspace}
            onToast={showToast}
          />
        </aside>
      )}

      {showSettings && (
        <AgentSettingsModal
          agents={agents}
          onClose={() => setShowSettings(false)}
          onSaveAgent={handleSaveAgent}
          onToast={showToast}
        />
      )}

      {toast && (
        <div className="toast-banner" role="status">
          {toast}
        </div>
      )}
    </div>
  )
}
