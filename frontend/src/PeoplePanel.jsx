import { useState } from 'react'
import { deleteContributor, mergeContributors, renameContributor, resetContributors } from './api.js'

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

  const resetAll = () => {
    const ok = window.confirm(
      '팀원 묶기를 처음 상태로 되돌릴까요?\n\n삭제한 팀원이 다시 나타나고, 병합과 이름 변경도 모두 초기화됩니다.',
    )
    if (ok) run(() => resetContributors(slug))
  }

  // 메뉴 값: 'merge:<대상 id>' 또는 'delete'
  const onAction = (c, e) => {
    const value = e.target.value
    e.target.value = ''   // 취소해도 메뉴가 '병합/삭제'로 돌아오게 (같은 항목을 다시 고를 수 있도록)
    if (!value) return
    if (value === 'delete') {
      const ok = window.confirm(
        `정말 삭제하시겠습니까?\n\n'${c.display_name}'의 활동이 점수·차트·표에서 모두 빠집니다.\n` +
        `실수로 삭제했다면 '세팅 초기화'로 되돌릴 수 있습니다.`,
      )
      if (ok) run(() => deleteContributor(slug, c.id))
      return
    }
    run(() => mergeContributors(slug, c.id, Number(value.split(':')[1])))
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
        <button className="ghost small-btn" disabled={busy} onClick={resetAll}>
          세팅 초기화
        </button>
      </div>
      <p className="muted small">
        한 사람이 여러 계정으로 커밋했다면 병합하고, 팀원이 아닌 사람은 삭제하세요. 이름을 누르면 표시 이름을 바꿀 수 있습니다.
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
                  onChange={(e) => onAction(c, e)}
                  aria-label={`${c.display_name} 병합 또는 삭제`}
                >
                  <option value="">병합/삭제</option>
                  <optgroup label="다른 팀원에게 병합">
                    {contributors.filter((o) => o.id !== c.id).map((o) => (
                      <option key={o.id} value={`merge:${o.id}`}>→ {o.display_name}</option>
                    ))}
                  </optgroup>
                  <option value="delete">삭제</option>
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
