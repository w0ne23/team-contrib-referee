import { useEffect, useMemo, useState } from 'react'
import { getActivity, getAnalysis, getContributors, getScore, getWeekly } from './api.js'
import ActivityTable from './ActivityTable.jsx'
import ScoreSection from './ScoreSection.jsx'
import PeoplePanel from './PeoplePanel.jsx'
import { MAX_SERIES, OTHER_LABEL, SERIES } from './palette.js'
import WeeklyChart from './WeeklyChart.jsx'

const METRICS = {
  commits: { label: '커밋 수', unit: '건', pick: (m) => m.commits },
  lines: { label: '변경 줄 수', unit: '줄', pick: (m) => m.additions.map((a, i) => a + m.deletions[i]) },
}

const RANGES = [
  { key: 'all', label: '전체' },
  { key: 26, label: '최근 26주' },
  { key: 12, label: '최근 12주' },
]

const sum = (xs) => xs.reduce((a, b) => a + b, 0)

// 총 커밋 순으로 색을 고정. 8명을 넘으면 상위 7명 + "기타"
function assignSeries(members) {
  const colored = (i) => ({ light: SERIES.light[i], dark: SERIES.dark[i] })
  if (members.length <= MAX_SERIES) {
    return members.map((m, i) => ({ ...m, label: m.login, color: colored(i) }))
  }
  const head = members.slice(0, MAX_SERIES - 1)
  const rest = members.slice(MAX_SERIES - 1)
  const merge = (key) => rest[0][key].map((_, i) => sum(rest.map((m) => m[key][i])))
  const other = {
    login: `${OTHER_LABEL} ${rest.length}명`,
    avatar_url: null,
    commits: merge('commits'),
    additions: merge('additions'),
    deletions: merge('deletions'),
    isOther: true,
  }
  return [...head, other].map((m, i) => ({ ...m, label: m.login, color: colored(i) }))
}

export default function AnalysisPage({ slug }) {
  const [info, setInfo] = useState(null)
  const [weekly, setWeekly] = useState(null)
  const [activity, setActivity] = useState(null)
  const [contributors, setContributors] = useState(null)
  const [score, setScore] = useState(null)
  const [error, setError] = useState(null)
  const [metric, setMetric] = useState('commits')
  const [range, setRange] = useState('all')
  const [copied, setCopied] = useState(false)

  // 수집 완료 후(또는 팀원 묶기 변경 후) 차트·요약·팀원을 함께 다시 불러온다
  const loadResults = async () => {
    const [w, act, c, sc] = await Promise.all([
      getWeekly(slug), getActivity(slug), getContributors(slug), getScore(slug),
    ])
    setScore(sc)
    setWeekly(w)
    setActivity(act)
    setContributors(c.contributors)
  }

  // 수집이 끝날 때까지 상태를 폴링. 주간 통계 단계가 끝나면 차트를 먼저 보여 준다.
  useEffect(() => {
    let alive = true
    let timer
    let previewLoaded = false
    const tick = async () => {
      try {
        const a = await getAnalysis(slug)
        if (!alive) return
        setInfo(a)
        if (a.status === 'pending') {
          if (a.preview_ready && !previewLoaded) {
            previewLoaded = true
            const w = await getWeekly(slug)
            if (alive) setWeekly(w)
          }
          timer = setTimeout(tick, 1500)
        } else if (a.status === 'ready') {
          await loadResults()
        }
      } catch (err) {
        if (alive) setError(err.message)
      }
    }
    tick()
    return () => { alive = false; clearTimeout(timer) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slug])

  const series = useMemo(() => (weekly ? assignSeries(weekly.members) : []), [weekly])

  const view = useMemo(() => {
    if (!weekly || weekly.weeks.length === 0) return null
    const n = weekly.weeks.length
    const start = range === 'all' ? 0 : Math.max(0, n - range)
    const m = METRICS[metric]
    const rows = series.map((s) => {
      const commits = s.commits.slice(start)
      const lines = METRICS.lines.pick(s).slice(start)
      return {
        ...s,
        values: m.pick(s).slice(start),
        totalCommits: sum(commits),
        totalLines: sum(lines),
        activeWeeks: commits.filter((c, i) => c > 0 || lines[i] > 0).length,
      }
    })
    const teamCommits = sum(rows.map((r) => r.totalCommits)) || 1
    const teamLines = sum(rows.map((r) => r.totalLines)) || 1
    return { weeks: weekly.weeks.slice(start), rows, teamCommits, teamLines }
  }, [weekly, series, metric, range])

  const share = async () => {
    await navigator.clipboard.writeText(window.location.href)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  if (error) return <section className="panel"><p className="error" role="alert">{error}</p></section>
  if (!info) return <section className="panel"><p className="muted">불러오는 중…</p></section>

  const { repo, job } = info

  return (
    <section className="panel">
      <div className="page-head">
        <div>
          <h1><a href={repo.url} target="_blank" rel="noreferrer">{repo.owner}/{repo.name}</a></h1>
          {repo.last_synced_at && (
            <p className="muted small">마지막 수집 {new Date(repo.last_synced_at).toLocaleString('ko-KR')} · 기본 브랜치 기준</p>
          )}
        </div>
        <button className="ghost" onClick={share}>{copied ? '링크 복사됨' : '공유 링크 복사'}</button>
      </div>

      {info.status === 'pending' && (
        <div className="progress" role="status">
          <p>
            GitHub에서 활동 기록을 가져오는 중입니다
            {job && <> · {job.stage_index}/{job.stage_count} 단계 <strong>{job.stage_label}</strong></>}
            {job?.error && <span className="muted"> ({job.error})</span>}
          </p>
          <div className="bar"><div style={{ width: `${Math.max(5, job?.overall_progress ?? 0)}%` }} /></div>
          {weekly && <p className="muted small">주간 통계를 먼저 보여 드립니다. 나머지 지표는 수집이 끝나면 나타납니다.</p>}
        </div>
      )}

      {info.status === 'failed' && (
        <p className="error" role="alert">수집에 실패했습니다. {job?.error}</p>
      )}

      {score && <ScoreSection slug={slug} score={score} onSettingsSaved={async () => setScore(await getScore(slug))} />}

      {weekly && score && <h2 className="section-title section-gap">주간 활동</h2>}
      {weekly && !view && <p className="muted">이 레포에는 아직 커밋 기록이 없습니다.</p>}

      {view && (
        <>
          <div className="controls" role="toolbar" aria-label="차트 설정">
            <div className="segmented" role="group" aria-label="지표">
              {Object.entries(METRICS).map(([k, m]) => (
                <button key={k} aria-pressed={metric === k} onClick={() => setMetric(k)}>{m.label}</button>
              ))}
            </div>
            <div className="segmented" role="group" aria-label="기간">
              {RANGES.map((r) => (
                <button key={r.key} aria-pressed={range === r.key} onClick={() => setRange(r.key)}>{r.label}</button>
              ))}
            </div>
          </div>

          <h2 className="chart-title">팀원별 주간 {METRICS[metric].label}</h2>
          <WeeklyChart weeks={view.weeks} series={view.rows} unit={METRICS[metric].unit} />

          <div className="table-scroll">
          <table className="summary">
            <caption>선택한 기간의 팀원별 합계 (총 커밋 순)</caption>
            <thead>
              <tr>
                <th scope="col">팀원</th>
                <th scope="col" className="num">커밋</th>
                <th scope="col" className="num">커밋 비중</th>
                <th scope="col" className="num">변경 줄</th>
                <th scope="col" className="num">줄 비중</th>
                <th scope="col" className="num">활동한 주</th>
              </tr>
            </thead>
            <tbody>
              {view.rows.map((r) => (
                <tr key={r.label}>
                  <th scope="row">
                    <span className="swatch" style={{ '--c-light': r.color.light, '--c-dark': r.color.dark }} aria-hidden="true" />
                    {r.avatar_url && <img src={`${r.avatar_url}&s=48`} alt="" className="avatar" />}
                    {r.label}
                  </th>
                  <td className="num">{r.totalCommits.toLocaleString()}</td>
                  <td className="num">{((r.totalCommits / view.teamCommits) * 100).toFixed(1)}%</td>
                  <td className="num">{r.totalLines.toLocaleString()}</td>
                  <td className="num">{((r.totalLines / view.teamLines) * 100).toFixed(1)}%</td>
                  <td className="num">{r.activeWeeks} / {view.weeks.length}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
          <p className="muted small note">
            주간 통계는 GitHub가 계산한 기본 브랜치 기준 값입니다. 변경 줄 수에는 lock 파일이나 빌드 결과물도 포함될 수 있어,
            파일 제외 규칙과 기여도 점수는 다음 단계에서 추가됩니다. 결과는 참고 지표이며 최종 판단은 팀이 합니다.
          </p>
        </>
      )}

      {activity && <ActivityTable activity={activity} />}
      {contributors && <PeoplePanel slug={slug} contributors={contributors} onChanged={loadResults} />}
    </section>
  )
}
