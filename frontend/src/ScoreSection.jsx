import { useEffect, useState } from 'react'
import { getSettings, putSettings } from './api.js'
import ScoreChart from './ScoreChart.jsx'

export const METRIC_LABELS = {
  code: { label: '코드', hint: '제외 파일을 뺀 변경 줄 (커밋당 최대 500줄)' },
  pr: { label: 'PR', hint: '병합된 PR 수' },
  review: { label: '리뷰', hint: '남의 PR 리뷰 + 코드 코멘트 × 0.5' },
  consistency: { label: '꾸준함', hint: '커밋이 있는 주의 수' },
  issue: { label: '이슈', hint: '연 이슈 + 닫은 이슈' },
}

const FLAGS = {
  DEADLINE_RUSH: { label: '마감 직전 몰아치기', desc: '커밋의 절반 이상이 기간 마지막 3일에 몰려 있음', level: 'warn' },
  SOLO_HEAVY: { label: '코드 쏠림', desc: '팀 코드의 70% 이상을 혼자 작성', level: 'warn' },
  INACTIVE: { label: '활동 적음', desc: '커밋이 있는 주가 전체의 20% 미만', level: 'warn' },
  UNLINKED_EMAIL: { label: '이메일 커밋 포함', desc: 'GitHub 계정과 연결되지 않은 이메일 커밋을 묶었음. 팀원 묶기에서 확인하세요', level: 'info' },
}

const pct = (x) => `${(x * 100).toFixed(0)}%`

function Flag({ code }) {
  const f = FLAGS[code] ?? { label: code, desc: '', level: 'info' }
  return (
    <span className={`flag flag-${f.level}`} title={f.desc}>
      <span aria-hidden="true">{f.level === 'warn' ? '⚠' : 'ℹ'}</span> {f.label}
    </span>
  )
}

function SettingsForm({ slug, onSaved }) {
  const [form, setForm] = useState(null)
  const [defaults, setDefaults] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    getSettings(slug).then((s) => {
      setDefaults(s.defaults)
      setForm({
        weights: s.weights,
        period_start: s.period_start ?? '',
        period_end: s.period_end ?? '',
        patterns: s.exclude_patterns.join('\n'),
      })
    }).catch((e) => setError(e.message))
  }, [slug])

  if (!form) return error ? <p className="error">{error}</p> : null

  const total = Object.values(form.weights).reduce((a, b) => a + b, 0)
  const setWeight = (k, v) => setForm({ ...form, weights: { ...form.weights, [k]: Number(v) } })

  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await putSettings(slug, {
        weights: form.weights,
        period_start: form.period_start || null,
        period_end: form.period_end || null,
        exclude_patterns: form.patterns.split('\n'),
      })
      await onSaved()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const resetDefaults = () => setForm({
    ...form, weights: { ...defaults.weights }, patterns: defaults.exclude_patterns.join('\n'),
  })

  return (
    <form className="settings" onSubmit={save}>
      <fieldset>
        <legend>지표별 가중치 <span className="muted small">합계 {total}</span></legend>
        {Object.entries(METRIC_LABELS).map(([k, m]) => (
          <label key={k} className="weight-row">
            <span className="weight-name" title={m.hint}>{m.label}</span>
            <input type="range" min="0" max="100" step="5" value={form.weights[k] ?? 0}
              aria-label={`${m.label} 가중치`}
              aria-valuetext={`${m.label} ${form.weights[k] ?? 0}`}
              onChange={(e) => setWeight(k, e.target.value)} />
            <span className="weight-val">{total ? Math.round(((form.weights[k] ?? 0) / total) * 100) : 0}%</span>
          </label>
        ))}
      </fieldset>

      <fieldset>
        <legend>분석 기간 <span className="muted small">비우면 첫 커밋 ~ 마지막 커밋</span></legend>
        <div className="period">
          <input type="date" value={form.period_start} aria-label="시작일"
            onChange={(e) => setForm({ ...form, period_start: e.target.value })} />
          <span>~</span>
          <input type="date" value={form.period_end} aria-label="종료일"
            onChange={(e) => setForm({ ...form, period_end: e.target.value })} />
        </div>
        <p className="muted small">종료일을 과제 마감일로 두면 "마감 직전 몰아치기"를 정확히 판단합니다.</p>
      </fieldset>

      <fieldset>
        <legend>코드 줄 수에서 제외할 파일 <span className="muted small">한 줄에 하나</span></legend>
        <textarea rows="5" value={form.patterns} spellCheck="false" aria-label="제외할 파일 패턴, 한 줄에 하나"
          onChange={(e) => setForm({ ...form, patterns: e.target.value })} />
        <p className="muted small">
          <code>package-lock.json</code>처럼 이름만 쓰면 모든 폴더에서, <code>dist/**</code>처럼 쓰면 그 폴더 전체를 뺍니다.
        </p>
      </fieldset>

      {error && <p className="error" role="alert">{error}</p>}
      <div className="settings-actions">
        <button type="button" className="ghost" onClick={resetDefaults} disabled={busy}>기본값으로</button>
        <button type="submit" disabled={busy || total === 0}>{busy ? '계산 중…' : '적용하고 다시 계산'}</button>
      </div>
    </form>
  )
}

export default function ScoreSection({ slug, score, onSettingsSaved }) {
  const [open, setOpen] = useState(false)
  const { members, period, weights_dropped: dropped, coverage } = score
  const hasScore = members.some((m) => m.score != null)

  return (
    <section className="block score-block">
      <div className="block-head">
        <h2 className="section-title">기여도 점수</h2>
        <button className="ghost small-btn" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? '기준 설정 닫기' : '기준 설정'}
        </button>
      </div>
      <p className="muted small">
        {period.start} ~ {period.end} ({period.weeks}주){period.custom ? ' · 직접 지정한 기간' : ''} ·
        팀 평균이 100점이 되도록 맞춘 점수입니다. 참고 지표이며 최종 판단은 팀이 합니다.
      </p>

      {open && <SettingsForm slug={slug} onSaved={async () => { await onSettingsSaved(); setOpen(false) }} />}

      {!hasScore ? (
        <p className="muted">이 기간에는 점수를 계산할 활동이 없습니다.</p>
      ) : (
        <>
          <ScoreChart members={members} />
          <div className="table-scroll">
            <table className="summary">
              <caption>지표별 팀 내 몫 (팀 전체를 100%로 봤을 때 각자의 비율)</caption>
              <thead>
                <tr>
                  <th scope="col">팀원</th>
                  <th scope="col" className="num">점수</th>
                  {Object.entries(METRIC_LABELS).map(([k, m]) => (
                    <th key={k} scope="col" className="num" title={m.hint}>
                      {m.label}{dropped.includes(k) && <span className="muted"> (제외)</span>}
                    </th>
                  ))}
                  <th scope="col">확인할 점</th>
                </tr>
              </thead>
              <tbody>
                {members.map((m) => (
                  <tr key={m.id}>
                    <th scope="row">
                      {m.avatar_url && <img src={`${m.avatar_url}&s=48`} alt="" className="avatar" />}
                      {m.display_name}
                    </th>
                    <td className="num strong">{m.score?.toFixed(1) ?? '—'}</td>
                    {Object.keys(METRIC_LABELS).map((k) => (
                      <td key={k} className="num">{pct(m.shares[k])}</td>
                    ))}
                    <td className="flags">{m.flags.length ? m.flags.map((f) => <Flag key={f} code={f} />) : <span className="muted">—</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {dropped.length > 0 && (
            <p className="muted small note">
              팀 전체 활동이 0인 지표({dropped.map((k) => METRIC_LABELS[k].label).join(', ')})는 가중치에서 빼고 계산했습니다.
            </p>
          )}
          {coverage.commits_with_lines < coverage.commits_total && (
            <p className="muted small note">
              커밋 {coverage.commits_total}개 중 {coverage.commits_total - coverage.commits_with_lines}개는 변경 줄 수를 가져오지 못해 코드 지표에서 0줄로 계산했습니다.
            </p>
          )}
        </>
      )}
    </section>
  )
}
