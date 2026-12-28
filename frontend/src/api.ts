import type {
  AgentConfig,
  AgentConfigUpdate,
  AttachmentRecord,
  BridgeInfo,
  BridgePendingState,
  DebatePhase,
  HealthInfo,
  MessageRecord,
  RoomCreateInput,
  RoomDetail,
  RoomStatus,
  RoomSummary,
  WorkspaceFileRecord,
} from './types'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  })
  if (!res.ok) {
    let detail = `요청 실패 (${res.status})`
    try {
      const data = await res.json()
      if (data?.detail) detail = String(data.detail)
    } catch {
      // ignore json parse error
    }
    throw new Error(detail)
  }
  if (res.status === 204) {
    return undefined as T
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () => request<HealthInfo>('/api/health'),
  authStatus: () =>
    request<{ auth_enabled: boolean; authenticated: boolean }>('/api/auth/status'),
  login: (password: string) =>
    request<{ ok: boolean; authenticated: boolean }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ password }),
    }),
  logout: () =>
    request<{ ok: boolean; authenticated: boolean }>('/api/auth/logout', {
      method: 'POST',
    }),

  listAgents: () => request<AgentConfig[]>('/api/agents'),
  updateAgent: (agentId: string, patch: AgentConfigUpdate) =>
    request<AgentConfig>(`/api/agents/${encodeURIComponent(agentId)}`, {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),

  getBridgeInfo: () => request<BridgeInfo>('/api/bridge/info'),
  rotateBridgeToken: () =>
    request<BridgeInfo>('/api/bridge/rotate-token', { method: 'POST' }),

  listRooms: (q?: string) => {
    const qs = q && q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ''
    return request<RoomSummary[]>(`/api/rooms${qs}`)
  },
  createRoom: (payload: RoomCreateInput) =>
    request<RoomDetail>('/api/rooms', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getRoom: (roomId: string) =>
    request<RoomDetail>(`/api/rooms/${encodeURIComponent(roomId)}`),
  deleteRoom: (roomId: string) =>
    request<void>(`/api/rooms/${encodeURIComponent(roomId)}`, {
      method: 'DELETE',
    }),

  startRoom: (roomId: string) =>
    request<{ ok: boolean }>(`/api/rooms/${encodeURIComponent(roomId)}/start`, {
      method: 'POST',
    }),
  pauseRoom: (roomId: string) =>
    request<{ ok: boolean }>(`/api/rooms/${encodeURIComponent(roomId)}/pause`, {
      method: 'POST',
    }),
  resumeRoom: (roomId: string) =>
    request<{ ok: boolean }>(`/api/rooms/${encodeURIComponent(roomId)}/resume`, {
      method: 'POST',
    }),
  interject: (roomId: string, content: string, resumeIfPaused = true) =>
    request<{ ok: boolean }>(`/api/rooms/${encodeURIComponent(roomId)}/interject`, {
      method: 'POST',
      body: JSON.stringify({ content, resume_if_paused: resumeIfPaused }),
    }),
  synthesizeNow: (roomId: string) =>
    request<{ ok: boolean }>(`/api/rooms/${encodeURIComponent(roomId)}/synthesize`, {
      method: 'POST',
    }),
  stopRoom: (roomId: string) =>
    request<{ ok: boolean }>(`/api/rooms/${encodeURIComponent(roomId)}/stop`, {
      method: 'POST',
    }),
  followUp: (roomId: string, content: string, maxRounds = 1) =>
    request<{ ok: boolean }>(`/api/rooms/${encodeURIComponent(roomId)}/followup`, {
      method: 'POST',
      body: JSON.stringify({ content, max_rounds: maxRounds }),
    }),

  submitBridgeReply: (roomId: string, agentId: string, content: string) =>
    request<{ ok: boolean }>(`/api/rooms/${encodeURIComponent(roomId)}/bridge/reply`, {
      method: 'POST',
      body: JSON.stringify({ agent_id: agentId, content }),
    }),
  skipBridge: (roomId: string, agentId?: string) => {
    const qs = agentId ? `?agent_id=${encodeURIComponent(agentId)}` : ''
    return request<{ ok: boolean }>(
      `/api/rooms/${encodeURIComponent(roomId)}/bridge/skip${qs}`,
      { method: 'POST' },
    )
  },

  listAttachments: (roomId: string) =>
    request<AttachmentRecord[]>(
      `/api/rooms/${encodeURIComponent(roomId)}/attachments`,
    ),
  uploadAttachment: async (roomId: string, file: File): Promise<AttachmentRecord> => {
    const form = new FormData()
    form.append('file', file)
    const res = await fetch(
      `/api/rooms/${encodeURIComponent(roomId)}/attachments`,
      { method: 'POST', body: form },
    )
    if (!res.ok) {
      let detail = `업로드 실패 (${res.status})`
      try {
        const data = await res.json()
        if (data?.detail) detail = String(data.detail)
      } catch {
        // ignore
      }
      throw new Error(detail)
    }
    return res.json() as Promise<AttachmentRecord>
  },
  deleteAttachment: (roomId: string, attId: string) =>
    request<void>(
      `/api/rooms/${encodeURIComponent(roomId)}/attachments/${encodeURIComponent(attId)}`,
      { method: 'DELETE' },
    ),
  attachmentFileUrl: (roomId: string, attId: string) =>
    `/api/rooms/${encodeURIComponent(roomId)}/attachments/${encodeURIComponent(attId)}/file`,

  listWorkspace: (roomId: string) =>
    request<WorkspaceFileRecord[]>(
      `/api/rooms/${encodeURIComponent(roomId)}/workspace`,
    ),
  upsertWorkspace: (
    roomId: string,
    filename: string,
    content: string,
    authorAgent = 'user',
  ) =>
    request<WorkspaceFileRecord>(
      `/api/rooms/${encodeURIComponent(roomId)}/workspace`,
      {
        method: 'PUT',
        body: JSON.stringify({
          filename,
          content,
          author_agent: authorAgent,
        }),
      },
    ),
  listWorkspaceVersions: (roomId: string, filename: string) =>
    request<WorkspaceFileRecord[]>(
      `/api/rooms/${encodeURIComponent(roomId)}/workspace/versions?filename=${encodeURIComponent(filename)}`,
    ),

  exportUrl: (roomId: string, mode: 'summary' | 'full') =>
    `/api/rooms/${encodeURIComponent(roomId)}/export?mode=${mode}`,
}

export interface RoomStreamHandlers {
  onRoomStatus?: (data: {
    status: RoomStatus
    current_round?: number
    max_rounds?: number
    used_tokens?: number
    token_budget?: number
  }) => void
  onRoundStart?: (data: { round_no: number; phase: DebatePhase }) => void
  onTurnStart?: (data: {
    agent_id: string
    display_name: string
    round_no: number
    phase: DebatePhase
    mode: string
  }) => void
  onMessageChunk?: (data: {
    agent_id: string
    round_no: number
    phase: DebatePhase
    delta: string
  }) => void
  onMessageComplete?: (msg: MessageRecord) => void
  onBridgeWaiting?: (pending: BridgePendingState) => void
  onWorkspaceUpdated?: (file: WorkspaceFileRecord) => void
  onFinalResult?: (data: {
    synthesizer_agent: string
    final_result_md: string
  }) => void
  onBudgetExceeded?: (data: { used_tokens: number; token_budget: number }) => void
  onErrorEvent?: (data: { message: string }) => void
}

export function openRoomStream(
  roomId: string,
  handlers: RoomStreamHandlers,
): () => void {
  const es = new EventSource(`/api/rooms/${encodeURIComponent(roomId)}/stream`)

  const bind = <T>(eventName: string, fn?: (data: T) => void) => {
    if (!fn) return
    es.addEventListener(eventName, (evt) => {
      try {
        const parsed = JSON.parse((evt as MessageEvent).data) as T
        fn(parsed)
      } catch {
        // ignore malformed chunk
      }
    })
  }

  bind('room_status', handlers.onRoomStatus)
  bind('round_start', handlers.onRoundStart)
  bind('turn_start', handlers.onTurnStart)
  bind('message_chunk', handlers.onMessageChunk)
  bind('message_complete', handlers.onMessageComplete)
  bind('bridge_waiting', handlers.onBridgeWaiting)
  bind('workspace_updated', handlers.onWorkspaceUpdated)
  bind('final_result', handlers.onFinalResult)
  bind('budget_exceeded', handlers.onBudgetExceeded)
  bind('error', handlers.onErrorEvent)

  return () => {
    es.close()
  }
}
