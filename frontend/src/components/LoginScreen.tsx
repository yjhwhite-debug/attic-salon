import React, { useState } from 'react'
import { Lock } from 'lucide-react'
import { api } from '../api'

interface LoginScreenProps {
  onSuccess: () => void
}

export const LoginScreen: React.FC<LoginScreenProps> = ({ onSuccess }) => {
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!password.trim() || submitting) return
    setSubmitting(true)
    setError(null)
    try {
      await api.login(password)
      onSuccess()
    } catch (err) {
      setError(err instanceof Error ? err.message : '로그인에 실패했습니다.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div
      className="empty-stage"
      style={{ height: '100vh', background: 'var(--bg-canvas)' }}
    >
      <div className="welcome-card" style={{ maxWidth: 420 }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            marginBottom: 10,
          }}
        >
          <Lock size={20} style={{ color: 'var(--accent)' }} />
          <h1 className="brand-title" style={{ fontSize: '1.35rem' }}>
            Attic Salon
          </h1>
        </div>
        <p className="welcome-desc" style={{ marginBottom: 20 }}>
          시놀로지 NAS 다락방 살롱에 접속하려면 설정된 관리자 비밀번호를
          입력하세요.
        </p>

        <form onSubmit={handleSubmit}>
          <div className="form-field">
            <label className="form-label" htmlFor="input-admin-password">
              관리자 비밀번호
            </label>
            <input
              id="input-admin-password"
              type="password"
              className="form-input"
              placeholder="ADMIN_PASSWORD 입력"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoFocus
              required
            />
          </div>

          {error && (
            <div className="error-banner" style={{ marginBottom: 14 }}>
              {error}
            </div>
          )}

          <button
            id="btn-admin-login"
            type="submit"
            className="btn btn-primary btn-full"
            disabled={submitting || !password.trim()}
          >
            {submitting ? '확인 중...' : '다락방 입장하기'}
          </button>
        </form>
      </div>
    </div>
  )
}
