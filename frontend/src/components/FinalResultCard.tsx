import React, { useState } from 'react'
import { Check, ChevronDown, ChevronUp, Copy, Download, Sparkles } from 'lucide-react'
import { api } from '../api'
import { MarkdownView } from './MarkdownView'

interface FinalResultCardProps {
  roomId: string
  synthesizerLabel: string
  content: string
  onToast: (msg: string) => void
}

export const FinalResultCard: React.FC<FinalResultCardProps> = ({
  roomId,
  synthesizerLabel,
  content,
  onToast,
}) => {
  const [collapsed, setCollapsed] = useState(false)
  const [copied, setCopied] = useState(false)

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(content)
      setCopied(true)
      onToast('최종 결론을 클립보드에 복사했습니다.')
      setTimeout(() => setCopied(false), 1800)
    } catch {
      onToast('복사에 실패했습니다. 브라우저 권한을 확인해 주세요.')
    }
  }

  return (
    <section
      id="final-result-card"
      className="verdict-card"
      aria-label="최종 합의 결과"
    >
      <div className="verdict-header">
        <div className="verdict-title-group">
          <Sparkles size={18} className="verdict-icon" />
          <div>
            <h2 className="verdict-title">최종 합의 결과값</h2>
            <div className="verdict-subtitle">
              종합 정리: {synthesizerLabel}
            </div>
          </div>
        </div>
        <div className="verdict-actions">
          <button
            id="btn-copy-final"
            type="button"
            className="btn btn-sm"
            onClick={handleCopy}
          >
            {copied ? <Check size={14} /> : <Copy size={14} />}
            복사
          </button>
          <a
            id="btn-export-summary"
            className="btn btn-sm"
            href={api.exportUrl(roomId, 'summary')}
            download
          >
            <Download size={14} />
            결론 .md
          </a>
          <a
            id="btn-export-full"
            className="btn btn-sm"
            href={api.exportUrl(roomId, 'full')}
            download
          >
            <Download size={14} />
            전체 .md
          </a>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => setCollapsed((v) => !v)}
            aria-label={collapsed ? '최종 결론 펼치기' : '최종 결론 접기'}
          >
            {collapsed ? <ChevronDown size={16} /> : <ChevronUp size={16} />}
          </button>
        </div>
      </div>
      {!collapsed && (
        <div className="verdict-body">
          <MarkdownView content={content} />
        </div>
      )}
    </section>
  )
}
