import { useEffect, useState } from 'react'
import Home from './Home.jsx'
import AnalysisPage from './AnalysisPage.jsx'

// 라우터 라이브러리 없이 두 화면만: "/" 와 "/r/:slug"
function slugFromPath() {
  const m = window.location.pathname.match(/^\/r\/([a-z0-9]{10})\/?$/)
  return m ? m[1] : null
}

export default function App() {
  const [slug, setSlug] = useState(slugFromPath)

  useEffect(() => {
    const onPop = () => setSlug(slugFromPath())
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  const go = (next) => {
    window.history.pushState({}, '', next ? `/r/${next}` : '/')
    setSlug(next)
  }

  return (
    <div className="app">
      <header className="topbar">
        <a href="/" className="brand" onClick={(e) => { e.preventDefault(); go(null) }}>
          Team Contrib Referee
        </a>
        <span className="tagline">GitHub 활동 기반 팀플 기여도 판정</span>
      </header>
      <main>
        {slug ? <AnalysisPage key={slug} slug={slug} /> : <Home onCreated={go} />}
      </main>
      <footer className="footer">
        <span>Team Contrib Referee · GitHub 활동 기반 팀플 기여도 판정</span>
        <a href="https://github.com/w0ne23/team-contrib-referee" target="_blank" rel="noreferrer">소스 코드</a>
      </footer>
    </div>
  )
}
