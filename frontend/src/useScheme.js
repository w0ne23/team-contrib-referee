import { useEffect, useState } from 'react'

const query = window.matchMedia('(prefers-color-scheme: dark)')

/** 'light' | 'dark' — OS 설정이 바뀌면 차트 색도 다시 그린다 */
export function useScheme() {
  const [dark, setDark] = useState(query.matches)
  useEffect(() => {
    const on = (e) => setDark(e.matches)
    query.addEventListener('change', on)
    return () => query.removeEventListener('change', on)
  }, [])
  return dark ? 'dark' : 'light'
}
