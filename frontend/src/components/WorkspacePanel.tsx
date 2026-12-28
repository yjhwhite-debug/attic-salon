import React, { useRef, useState } from 'react'
import {
  Copy,
  FileCode2,
  FileText,
  Image as ImageIcon,
  Paperclip,
  Plus,
  Save,
  Trash2,
  X,
} from 'lucide-react'
import { api } from '../api'
import type { AttachmentRecord, WorkspaceFileRecord } from '../types'

interface WorkspacePanelProps {
  roomId: string
  attachments: AttachmentRecord[]
  workspaceFiles: WorkspaceFileRecord[]
  onUploaded: (att: AttachmentRecord) => void
  onDeletedAttachment: (attId: string) => void
  onSavedWorkspace: (wf: WorkspaceFileRecord) => void
  onToast: (msg: string) => void
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export const WorkspacePanel: React.FC<WorkspacePanelProps> = ({
  roomId,
  attachments,
  workspaceFiles,
  onUploaded,
  onDeletedAttachment,
  onSavedWorkspace,
  onToast,
}) => {
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const [uploading, setUploading] = useState(false)
  const [editingFile, setEditingFile] = useState<{
    filename: string
    content: string
    isNew: boolean
    versions: WorkspaceFileRecord[]
    activeVersion: number | null
  } | null>(null)
  const [saving, setSaving] = useState(false)
  const [wsError, setWsError] = useState<string | null>(null)

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setUploading(true)
    try {
      const saved = await api.uploadAttachment(roomId, file)
      onUploaded(saved)
      onToast(`'${saved.filename}' 파일을 첨부했습니다.`)
    } catch (err) {
      onToast(err instanceof Error ? err.message : '파일 첨부에 실패했습니다.')
    } finally {
      setUploading(false)
    }
  }

  const openExistingFile = async (wf: WorkspaceFileRecord) => {
    setWsError(null)
    let versions: WorkspaceFileRecord[] = [wf]
    try {
      versions = await api.listWorkspaceVersions(roomId, wf.filename)
    } catch {
      // fallback to latest
    }
    setEditingFile({
      filename: wf.filename,
      content: wf.content,
      isNew: false,
      versions,
      activeVersion: wf.version,
    })
  }

  const openNewFile = () => {
    setWsError(null)
    setEditingFile({
      filename: 'draft.md',
      content: '# 공용 초안\n\n',
      isNew: true,
      versions: [],
      activeVersion: null,
    })
  }

  const handleSaveWorkspace = async () => {
    if (!editingFile || saving) return
    setSaving(true)
    setWsError(null)
    try {
      const saved = await api.upsertWorkspace(
        roomId,
        editingFile.filename.trim(),
        editingFile.content,
        'user',
      )
      onSavedWorkspace(saved)
      onToast(`'${saved.filename}' v${saved.version} 저장 완료`)
      setEditingFile(null)
    } catch (err) {
      setWsError(err instanceof Error ? err.message : '저장에 실패했습니다.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <div className="inspector-section">
        <div className="agent-roster-header" style={{ marginBottom: 4 }}>
          <h3 className="inspector-title">첨부 자료 ({attachments.length})</h3>
          <button
            id="btn-upload-attachment"
            type="button"
            className="btn btn-sm"
            disabled={uploading}
            onClick={() => fileInputRef.current?.click()}
          >
            <Paperclip size={13} />
            {uploading ? '업로드...' : '첨부'}
          </button>
          <input
            ref={fileInputRef}
            type="file"
            style={{ display: 'none' }}
            accept=".png,.jpg,.jpeg,.webp,.txt,.md,.csv,.json,.yaml,.yml,.py,.js,.ts,.html,.css,.pdf"
            onChange={handleFileChange}
          />
        </div>

        {attachments.length === 0 ? (
          <p className="muted-note">
            이미지(PNG/JPG/WEBP)나 문서(PDF/MD/TXT/CSV/코드)를 올리면 다음 턴부터
            에이전트들이 함께 검토합니다.
          </p>
        ) : (
          <div className="compact-list">
            {attachments.map((att) => (
              <div key={att.id} className="compact-card">
                <div className="compact-card-main">
                  <div className="compact-card-title">
                    {att.is_image ? (
                      <ImageIcon size={13} style={{ flexShrink: 0 }} />
                    ) : (
                      <FileText size={13} style={{ flexShrink: 0 }} />
                    )}
                    <a
                      href={api.attachmentFileUrl(roomId, att.id)}
                      target="_blank"
                      rel="noreferrer"
                      className="compact-link"
                      title={att.filename}
                    >
                      {att.filename}
                    </a>
                  </div>
                  <div className="compact-card-meta">
                    {formatBytes(att.size_bytes)}
                  </div>
                  {att.is_image && (
                    <img
                      src={api.attachmentFileUrl(roomId, att.id)}
                      alt={att.filename}
                      className="att-thumb"
                    />
                  )}
                </div>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  style={{ padding: 4 }}
                  aria-label={`${att.filename} 삭제`}
                  onClick={async () => {
                    await api.deleteAttachment(roomId, att.id)
                    onDeletedAttachment(att.id)
                    onToast('첨부 파일을 삭제했습니다.')
                  }}
                >
                  <Trash2 size={13} />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="inspector-section">
        <div className="agent-roster-header" style={{ marginBottom: 4 }}>
          <h3 className="inspector-title">
            공용 작업공간 ({workspaceFiles.length})
          </h3>
          <button
            id="btn-new-workspace-file"
            type="button"
            className="btn btn-sm"
            onClick={openNewFile}
          >
            <Plus size={13} />
            초안
          </button>
        </div>

        {workspaceFiles.length === 0 ? (
          <p className="muted-note">
            에이전트와 함께 다듬을 문서·코드 초안을 만들거나, 토론 중 생성된
            작업공간 파일이 버전별로 쌓입니다.
          </p>
        ) : (
          <div className="compact-list">
            {workspaceFiles.map((wf) => (
              <button
                key={wf.filename}
                type="button"
                className="compact-card clickable"
                onClick={() => void openExistingFile(wf)}
              >
                <div className="compact-card-main">
                  <div className="compact-card-title">
                    <FileCode2 size={13} style={{ flexShrink: 0 }} />
                    <span className="compact-link">{wf.filename}</span>
                  </div>
                  <div className="compact-card-meta">
                    v{wf.version} · {wf.author_agent}
                  </div>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>

      {editingFile && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          onClick={() => setEditingFile(null)}
        >
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h2 className="modal-title">
                {editingFile.isNew
                  ? '새 공용 작업공간 파일'
                  : `공용 작업공간: ${editingFile.filename}`}
              </h2>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setEditingFile(null)}
                aria-label="닫기"
              >
                <X size={16} />
              </button>
            </div>
            <div className="modal-body">
              {wsError && <div className="error-banner">{wsError}</div>}

              {editingFile.isNew ? (
                <div className="form-field" style={{ marginBottom: 0 }}>
                  <label className="form-label">
                    파일명 (허용: .md, .txt, .json, .csv, .yaml, .html, .py, .js, .ts)
                  </label>
                  <input
                    id="input-workspace-filename"
                    type="text"
                    className="form-input"
                    value={editingFile.filename}
                    onChange={(e) =>
                      setEditingFile({ ...editingFile, filename: e.target.value })
                    }
                  />
                </div>
              ) : (
                editingFile.versions.length > 0 && (
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 6,
                      flexWrap: 'wrap',
                    }}
                  >
                    <span className="form-label">버전 이력:</span>
                    {editingFile.versions.map((v) => (
                      <button
                        key={v.version}
                        type="button"
                        className={`sample-btn ${
                          editingFile.activeVersion === v.version ? 'active-pill' : ''
                        }`}
                        onClick={() =>
                          setEditingFile({
                            ...editingFile,
                            content: v.content,
                            activeVersion: v.version,
                          })
                        }
                      >
                        v{v.version} ({v.author_agent})
                      </button>
                    ))}
                  </div>
                )
              )}

              <textarea
                id="textarea-workspace-content"
                className="form-textarea"
                style={{
                  minHeight: 260,
                  fontFamily: 'var(--font-mono)',
                  fontSize: '0.84rem',
                }}
                value={editingFile.content}
                onChange={(e) =>
                  setEditingFile({ ...editingFile, content: e.target.value })
                }
              />

              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  gap: 8,
                }}
              >
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={async () => {
                    await navigator.clipboard.writeText(editingFile.content)
                    onToast('파일 내용을 클립보드에 복사했습니다.')
                  }}
                >
                  <Copy size={13} />
                  내용 복사
                </button>
                <button
                  id="btn-save-workspace-file"
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={saving || !editingFile.filename.trim()}
                  onClick={handleSaveWorkspace}
                >
                  <Save size={13} />
                  {saving ? '저장 중...' : '새 버전으로 저장'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
