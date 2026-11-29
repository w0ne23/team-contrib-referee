import { useState } from 'react'
import { createAnalysis } from './api.js'

export default function Home({ onCreated }) {
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const submit = async (e) => {
    e.preventDefault()
    if (!url.trim()) return
    setBusy(true)
    setError(null)
    try {
      const { slug } = await createAnalysis(url.trim())
      onCreated(slug)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <section className="hero">
      <h1>우리 팀, 누가 얼마나 했을까?</h1>
      <p className="lead">
        팀 프로젝트의 GitHub 레포 주소를 넣으면 팀원별 주간 활동을 보여 드립니다.
      </p>
      <form className="repo-form" onSubmit={submit}>
        <label htmlFor="repo-url" className="sr-only">GitHub 레포 주소</label>
        <input
          id="repo-url"
          type="text"
          placeholder="https://github.com/owner/repo"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          disabled={busy}
          autoFocus
        />
        <button type="submit" disabled={busy || !url.trim()}>
          {busy ? '확인 중…' : '분석하기'}
        </button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      <p className="hint">공개 레포만 지원합니다. 레포 주소 대신 <code>owner/repo</code> 형식도 됩니다.</p>
    </section>
  )
}
