async function request(path, options = {}) {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  const body = await res.json().catch(() => ({}))
  if (!res.ok) {
    const err = new Error(body.detail || `요청 실패 (${res.status})`)
    err.status = res.status
    throw err
  }
  return body
}

export const createAnalysis = (repoUrl) =>
  request('/api/analyses', { method: 'POST', body: JSON.stringify({ repo_url: repoUrl }) })

export const getAnalysis = (slug) => request(`/api/analyses/${slug}`)

export const getWeekly = (slug) => request(`/api/analyses/${slug}/weekly`)
