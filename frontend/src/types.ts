export type RoomStatus =
  | 'idle'
  | 'running'
  | 'waiting_for_bridge'
  | 'paused'
  | 'synthesizing'
  | 'done'
  | 'error'

export type DebatePhase =
  | 'user_query'
  | 'user_interjection'
  | 'proposal'
  | 'critique'
  | 'synthesis'
  | 'system'

export type AgentMode = 'api' | 'bridge' | 'mock'
export type AgentProvider = 'gemini' | 'openai_compat' | 'bridge'

export interface HealthInfo {
  status: string
  app_name: string
  env: string
  memory_rss_mb: number | null
}

export interface AgentConfig {
  agent_id: string
  display_name: string
  role_title: string
  persona_prompt: string
  mode: AgentMode
  provider: AgentProvider
  model_name: string
  base_url: string
  has_api_key: boolean
  enabled: boolean
  sort_order: number
}

export interface AgentConfigUpdate {
  display_name?: string
  role_title?: string
  persona_prompt?: string
  mode?: AgentMode
  provider?: AgentProvider
  model_name?: string
  base_url?: string
  api_key?: string
  enabled?: boolean
}

export interface MessageRecord {
  id: string
  room_id: string
  round_no: number
  phase: DebatePhase
  sender_type: 'user' | 'agent' | 'system'
  agent_id: string | null
  content: string
  input_tokens: number
  output_tokens: number
  created_at: string
}

export interface BridgePendingState {
  room_id: string
  agent_id: string
  round_no: number
  phase: DebatePhase
  prompt_text: string
  timeout_sec: number
}

export interface RoomSummary {
  id: string
  title: string
  topic: string
  status: RoomStatus
  max_rounds: number
  current_round: number
  token_budget: number
  used_tokens: number
  synthesizer_agent: string
  final_result_md: string | null
  created_at: string
  updated_at: string
}

export interface RoomDetail extends RoomSummary {
  messages: MessageRecord[]
  pending_bridge: BridgePendingState | null
}

export interface RoomCreateInput {
  title?: string
  topic: string
  max_rounds?: number
  token_budget?: number
  synthesizer_agent?: string
  auto_start?: boolean
}

export interface StreamingTurn {
  agent_id: string
  display_name: string
  round_no: number
  phase: DebatePhase
  content: string
}

export interface AttachmentRecord {
  id: string
  room_id: string
  filename: string
  mime_type: string
  size_bytes: number
  is_image: boolean
  extracted_preview: string | null
  created_at: string
}

export interface WorkspaceFileRecord {
  id: string
  room_id: string
  filename: string
  version: number
  author_agent: string
  content: string
  updated_at: string
}

export interface BridgeInfo {
  bridge_token: string
  mcp_path: string
  pickle_web_path: string
  pending_rooms: BridgePendingState[]
}
