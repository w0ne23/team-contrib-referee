import { useState } from 'react'
import { createAnalysis } from './api.js'
import { metricColor } from './metrics.js'
import { useScheme } from './useScheme.js'

const DEMO_SLUG = 'demoteam01'

const STEPS = [
  { n: '1', title: '레포 주소 붙여넣기', body: '로그인 없이 팀 프로젝트의 공개 GitHub 레포 주소만 붙여넣으면 됩니다.' },
  { n: '2', title: '활동 기록 자동 수집', body: '커밋, PR, 리뷰, 이슈를 가져오고, 다른 메일로 커밋한 기록도 같은 사람으로 묶어 측정합니다.' },
  { n: '3', title: '기여도 판정 확인', body: '팀 평균을 100점으로 맞춘 점수와 확인할 점을 보여 줍니다. 직접 비율을 조정하고 결과를 확인하세요.' },
]

const METRICS = [
  { key: 'code', name: '코드', weight: 40, desc: 'lock 파일·빌드 결과물을 뺀 변경 줄 수. 커밋 하나는 500줄까지만 인정합니다.' },
  { key: 'pr', name: 'PR', weight: 20, desc: '병합된 Pull Request 수' },
  { key: 'review', name: '리뷰', weight: 15, desc: '다른 팀원의 PR에 남긴 리뷰와 코드 코멘트' },
  { key: 'consistency', name: '꾸준함', weight: 15, desc: '커밋이 있는 주의 수. 마감 직전 몰아치기는 따로 표시합니다.' },
  { key: 'issue', name: '이슈', weight: 10, desc: '연 이슈와 닫은 이슈' },
]

/** 가중치 비율 막대. 조각 위에 이름과 %, 마우스를 올리거나(포커스·탭) 누르면 설명 말풍선 */
function WeightBar() {
  const scheme = useScheme()
  const [active, setActive] = useState(null)
  return (
    <div className="weight-bar" onMouseLeave={() => setActive(null)}>
      {METRICS.map((m) => (
        <div
          key={m.key}
          className={`weight-seg${active === m.key ? ' active' : ''}`}
          style={{ flexGrow: m.weight }}
          tabIndex={0}
          role="button"
          aria-describedby={`tip-${m.key}`}
          aria-label={`${m.name} ${m.weight}%`}
          onMouseEnter={() => setActive(m.key)}
          onFocus={() => setActive(m.key)}
          onBlur={() => setActive(null)}
          onClick={() => setActive(m.key)}   // 휴대폰: 누르면 열리고, 다른 곳을 누르면(blur) 닫힘
        >
          <span className="weight-name">{m.name}</span>
          <span className="weight-fill" style={{ background: metricColor(m.key, scheme) }} />
          <span className="weight-pct">{m.weight}%</span>
          <span id={`tip-${m.key}`} role="tooltip" className="weight-tip">
            <strong>{m.name} {m.weight}%</strong>
            {m.desc}
          </span>
        </div>
      ))}
    </div>
  )
}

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

  const openDemo = (e) => {
    e.preventDefault()
    onCreated(DEMO_SLUG)
  }

  return (
    <>
      <section className="hero">
        <p className="eyebrow">GitHub 기록으로 보는 팀플 기여도</p>
        <h1>팀프로젝트 내 기여도가 어떻게 될까?</h1>
        <p className="lead">
          커밋 수 뿐만 아니라 코드, PR, 리뷰, 꾸준함, 이슈를 종합해
          <strong> 팀 평균 100점</strong> 기준으로 기여도 판정
        </p>
        <form className="repo-form" onSubmit={submit}>
          <label htmlFor="repo-url" className="sr-only">GitHub 레포 주소</label>
          <input
            id="repo-url"
            type="text"
            inputMode="url"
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
        <p className="hint">
          공개 레포만 지원합니다. <code>owner/repo</code> 형식도 됩니다. ·{' '}
          <a href={`/r/${DEMO_SLUG}`} onClick={openDemo}>4인 데모 팀 결과 먼저 보기 →</a>
        </p>
      </section>

      <section className="home-block" aria-labelledby="how-title">
        <h2 id="how-title" className="section-title">사용 방법</h2>
        <ol className="steps">
          {STEPS.map((s) => (
            <li key={s.n}>
              <span className="step-n" aria-hidden="true">{s.n}</span>
              <div>
                <h3>{s.title}</h3>
                <p>{s.body}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>

      <section className="home-block" aria-labelledby="metric-title">
        <h2 id="metric-title" className="section-title">점수 산정 방식</h2>
        <p className="muted small">항목에 마우스를 올리면 설명이 나오며, 비율은 결과 화면의 <strong>기준 설정</strong>에서 바꿀 수 있습니다.</p>
        <WeightBar />
      </section>
    </>
  )
}
