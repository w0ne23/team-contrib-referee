import { useEffect, useState } from 'react'
import { getSettings, putSettings } from './api.js'
import Flag from './Flag.jsx'
import { METRIC_KEYS, METRIC_LABELS, metricColor } from './metrics.js'
import ScoreChart from './ScoreChart.jsx'
import { useScheme } from './useScheme.js'

const pct = (x) => `${(x * 100).toFixed(0)}%`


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

/** 일반 계산식 (설정한 가중치 기준). 활동이 없어 빠진 항목은 식 아래 안내 문구로 따로 알려 준다 */
function Formula({ score }) {
  const keys = METRIC_KEYS.filter((k) => (score.weights[k] ?? 0) > 0)
  const total = keys.reduce((a, k) => a + score.weights[k], 0)
  return (
    <div className="formula">
      <p className="formula-line">
        <span>점수 = 팀원 수 × 100 × (</span>
        {keys.map((k, i) => (
          <span key={k} className="formula-term">
            {i > 0 && ' + '}
            {Math.round((score.weights[k] / total) * 100)}% × {METRIC_LABELS[k].label} 몫
          </span>
        ))}
        <span>)</span>
      </p>
      <p className="formula-note">몫 = 내 활동량 ÷ 팀 전체 활동량 · 모두 똑같이 기여하면 전원 100점</p>
    </div>
  )
}

export default function ScoreSection({ slug, score, onSettingsSaved }) {
  const scheme = useScheme()
  const [open, setOpen] = useState(false)
  const { members, period, weights_dropped: dropped, coverage } = score
  const hasScore = members.some((m) => m.score != null)

  return (
    <section className="block score-block">
      <div className="block-head">
        <h2 className="section-title">점수 계산 방식</h2>
        <button className="ghost small-btn" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? '기준 설정 닫기' : '기준 설정'}
        </button>
      </div>
      <Formula score={score} />

      {open && <SettingsForm slug={slug} onSaved={async () => { await onSettingsSaved(); setOpen(false) }} />}

      {!hasScore ? (
        <p className="muted">이 기간에는 점수를 계산할 활동이 없습니다.</p>
      ) : (
        <>
          <ScoreChart score={score} />
          <div className="table-scroll">
            <table className="summary">
              <caption>지표별 팀 내 몫 (팀 전체를 100%로 봤을 때 각자의 비율)</caption>
              <thead>
                <tr>
                  <th scope="col">팀원</th>
                  <th scope="col" className="num">점수</th>
                  {Object.entries(METRIC_LABELS).map(([k, m]) => (
                    <th key={k} scope="col" className="num" title={m.hint}>
                      <span className="swatch inline" style={{ background: metricColor(k, scheme) }} aria-hidden="true" />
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
