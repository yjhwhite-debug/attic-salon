import React from 'react'
import { LogOut, Plus, Search, Settings, Trash2, X } from 'lucide-react'
import type { AgentConfig, HealthInfo, RoomStatus, RoomSummary } from '../types'

interface SidebarProps {
  rooms: RoomSummary[]
  selectedRoomId: string | null
  searchQuery: string
  agents: AgentConfig[]
  health: HealthInfo | null
  authEnabled: boolean
  mobileOpen: boolean
  onCloseMobile: () => void
  onSearchChange: (q: string) => void
  onSelectRoom: (roomId: string) => void
  onNewRoom: () => void
  onDeleteRoom: (roomId: string) => void
  onOpenSettings: () => void
  onLogout: () => void
}

const STATUS_SHORT: Record<RoomStatus, string> = {
  idle: '대기',
  running: '토론 중',
  waiting_for_bridge: '피클 대기',
  paused: '일시정지',
  synthesizing: '종합 중',
  done: '결론 완료',
  error: '오류',
}

export const Sidebar: React.FC<SidebarProps> = ({
  rooms,
  selectedRoomId,
  searchQuery,
  agents,
  health,
  authEnabled,
  mobileOpen,
  onCloseMobile,
  onSearchChange,
  onSelectRoom,
  onNewRoom,
  onDeleteRoom,
  onOpenSettings,
  onLogout,
}) => {
  return (
    <>
      {mobileOpen && (
        <div
          className="mobile-backdrop"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}
      <aside className={`sidebar ${mobileOpen ? 'mobile-open' : ''}`}>
        <div className="sidebar-brand">
          <div className="brand-lockup">
            <h1 className="brand-title">Attic Salon</h1>
            <span className="brand-subtitle">다락방 3인 AI 토론 살롱</span>
          </div>
          {mobileOpen && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={onCloseMobile}
              aria-label="사이드바 닫기"
            >
              <X size={16} />
            </button>
          )}
        </div>

        <div className="sidebar-actions">
          <button
            id="btn-new-debate"
            type="button"
            className="btn btn-primary btn-full"
            onClick={() => {
              onNewRoom()
              onCloseMobile()
            }}
          >
            <Plus size={16} />새 토론 열기
          </button>

          <div className="search-box">
            <Search size={14} />
            <input
              id="input-room-search"
              type="search"
              className="search-input"
              placeholder="토론방·대화 내용 검색 (FTS5)"
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
            />
          </div>
        </div>

        <div className="room-list">
          <div className="room-list-label">
            아카이브 ({rooms.length})
          </div>
          {rooms.length === 0 ? (
            <div
              style={{
                padding: '18px 10px',
                fontSize: '0.82rem',
                color: 'var(--ink-muted)',
                textAlign: 'center',
              }}
            >
              {searchQuery.trim()
                ? '검색 결과가 없습니다.'
                : '아직 열린 토론방이 없습니다.'}
            </div>
          ) : (
            rooms.map((room) => (
              <div
                key={room.id}
                role="button"
                tabIndex={0}
                className={`room-item ${room.id === selectedRoomId ? 'active' : ''}`}
                onClick={() => {
                  onSelectRoom(room.id)
                  onCloseMobile()
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    onSelectRoom(room.id)
                    onCloseMobile()
                  }
                }}
              >
                <div className="room-item-body">
                  <div className="room-item-title">{room.title}</div>
                  <div className="room-item-meta">
                    <span>{STATUS_SHORT[room.status]}</span>
                    <span>·</span>
                    <span>
                      R{room.current_round}/{room.max_rounds}
                    </span>
                  </div>
                </div>
                <button
                  type="button"
                  className="room-delete-btn"
                  title="토론방 삭제"
                  aria-label={`${room.title} 삭제`}
                  onClick={(e) => {
                    e.stopPropagation()
                    onDeleteRoom(room.id)
                  }}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))
          )}
        </div>

        <div className="sidebar-footer">
          <div className="agent-roster-header">
            <span className="agent-roster-title">참여 에이전트</span>
            <button
              id="btn-agent-settings"
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={onOpenSettings}
            >
              <Settings size={13} />
              설정
            </button>
          </div>
          <div className="agent-roster-list">
            {agents.map((agent) => (
              <div key={agent.agent_id} className="agent-pill-row">
                <div className="agent-pill-left">
                  <span className={`agent-dot ${agent.agent_id}`} />
                  <span className="agent-name-text">{agent.display_name}</span>
                </div>
                <span className={`mode-tag ${agent.mode}`}>
                  {agent.enabled ? agent.mode : 'off'}
                </span>
              </div>
            ))}
          </div>
          <div className="nas-footprint">
            <span>
              NAS 메모리{' '}
              {health?.memory_rss_mb != null
                ? `${health.memory_rss_mb.toFixed(1)} MB`
                : '연결 중...'}
            </span>
            {authEnabled && (
              <button
                id="btn-logout"
                type="button"
                className="btn btn-ghost btn-sm"
                style={{ padding: '2px 6px', fontSize: '0.72rem' }}
                onClick={onLogout}
              >
                <LogOut size={12} />
                로그아웃
              </button>
            )}
          </div>
        </div>
      </aside>
    </>
  )
}
