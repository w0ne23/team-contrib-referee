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

export const getActivity = (slug) => request(`/api/analyses/${slug}/activity`)

export const getContributors = (slug) => request(`/api/analyses/${slug}/contributors`)

export const mergeContributors = (slug, sourceId, targetId) =>
  request(`/api/analyses/${slug}/contributors/merge`, {
    method: 'POST',
    body: JSON.stringify({ source_id: sourceId, target_id: targetId }),
  })

export const deleteContributor = (slug, id) =>
  request(`/api/analyses/${slug}/contributors/${id}`, { method: 'DELETE' })

export const renameContributor = (slug, id, displayName) =>
  request(`/api/analyses/${slug}/contributors/${id}`, {
    method: 'PATCH',
    body: JSON.stringify({ display_name: displayName }),
  })

export const getScore = (slug) => request(`/api/analyses/${slug}/score`)

export const getSettings = (slug) => request(`/api/analyses/${slug}/settings`)

export const putSettings = (slug, settings) =>
  request(`/api/analyses/${slug}/settings`, { method: 'PUT', body: JSON.stringify(settings) })

export const resetContributors = (slug) =>
  request(`/api/analyses/${slug}/contributors/reset`, { method: 'POST' })
