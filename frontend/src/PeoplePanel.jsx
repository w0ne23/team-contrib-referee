import { useState } from 'react'
import { mergeContributors, renameContributor, resetContributors } from './api.js'

/**
 * 팀원 묶기: 한 사람이 여러 이메일·계정으로 커밋한 경우 하나로 합친다.
 * 변경하면 onChanged()로 상위 화면이 차트와 표를 다시 불러온다.
 */
export default function PeoplePanel({ slug, contributors, onChanged }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [editing, setEditing] = useState(null)   // { id, name }

  const run = async (fn) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
      await onChanged()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const merge = (sourceId, targetId) => {
    if (!targetId) return
    run(() => mergeContributors(slug, sourceId, Number(targetId)))
  }

  const saveName = (e) => {
    e.preventDefault()
    const { id, name } = editing
    setEditing(null)
    if (name.trim()) run(() => renameContributor(slug, id, name))
  }

  return (
    <section className="block">
      <div className="block-head">
        <h2 className="chart-title">팀원 묶기</h2>
        <button className="ghost small-btn" disabled={busy} onClick={() => run(() => resetContributors(slug))}>
          자동으로 다시 묶기
        </button>
      </div>
      <p className="muted small">
        한 사람이 여러 이메일이나 계정으로 커밋했다면 하나로 합쳐 주세요. 이름을 누르면 표시 이름을 바꿀 수 있습니다.
      </p>
      {error && <p className="error" role="alert">{error}</p>}
      <ul className="people">
        {contributors.map((c) => (
          <li key={c.id}>
            <div className="person-main">
              {c.avatar_url && <img src={`${c.avatar_url}&s=48`} alt="" className="avatar" />}
              {editing?.id === c.id ? (
                <form onSubmit={saveName} className="rename">
                  <input
                    value={editing.name}
                    onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                    maxLength={100}
                    autoFocus
                    aria-label="표시 이름"
                  />
                  <button type="submit" className="small-btn">저장</button>
                  <button type="button" className="ghost small-btn" onClick={() => setEditing(null)}>취소</button>
                </form>
              ) : (
                <button className="link" disabled={busy} onClick={() => setEditing({ id: c.id, name: c.display_name })}>
                  {c.display_name}
                </button>
              )}
              {contributors.length > 1 && (
                <select
                  value=""
                  disabled={busy}
                  onChange={(e) => merge(c.id, e.target.value)}
                  aria-label={`${c.display_name}을(를) 다른 팀원과 합치기`}
                >
                  <option value="">다른 팀원과 합치기…</option>
                  {contributors.filter((o) => o.id !== c.id).map((o) => (
                    <option key={o.id} value={o.id}>→ {o.display_name}</option>
                  ))}
                </select>
              )}
            </div>
            <ul className="aliases">
              {c.identities.map((i) => (
                <li key={i.id}>
                  {i.github_login ? `@${i.github_login}` : i.git_name || '이름 없음'}
                  {i.git_email && <span className="muted"> · {i.git_email}</span>}
                  {!i.linked && <span className="tag">계정 미연결</span>}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </section>
  )
}
