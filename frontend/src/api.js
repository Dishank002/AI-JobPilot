const JSON_HEADERS = { 'Content-Type': 'application/json' }

async function request(url, options = {}) {
  const res = await fetch(url, options)
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const err = new Error(data.error || data.message || `Request failed (${res.status})`)
    err.status = res.status
    err.data = data
    throw err
  }
  return data
}

export const api = {
  getStatus: () => request('/api/status'),
  openLogin: (portal) =>
    request('/api/agent/login', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify({ portal }),
    }),
  closeLogin: () =>
    request('/api/agent/login/close', {
      method: 'POST',
      headers: JSON_HEADERS,
    }),
  resetLock: () =>
    request('/api/agent/reset-lock', {
      method: 'POST',
      headers: JSON_HEADERS,
    }),
  startAgent: (portals, dailyCap, designations = null, includeRelated = true) =>
    request('/api/agent/start', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify({
        portals,
        daily_cap: dailyCap,
        designations,
        include_related: includeRelated,
      }),
    }),
  stopAgent: () =>
    request('/api/agent/stop', {
      method: 'POST',
      headers: JSON_HEADERS,
    }),
  getLogs: (afterId = null) =>
    request(afterId ? `/api/logs?after_id=${afterId}` : '/api/logs?limit=150'),
  clearLogs: () => request('/api/logs', { method: 'DELETE' }),
  getJobs: ({ status = 'ALL', portal = 'all', search = '' } = {}) => {
    const params = new URLSearchParams()
    if (status && status !== 'ALL') params.set('status', status)
    if (portal && portal !== 'all') params.set('portal', portal)
    if (search.trim()) params.set('search', search.trim())
    const qs = params.toString()
    return request(qs ? `/api/jobs?${qs}` : '/api/jobs')
  },
  updateJob: (id, payload) =>
    request(`/api/jobs/${id}`, {
      method: 'PATCH',
      headers: JSON_HEADERS,
      body: JSON.stringify(payload),
    }),
  deleteJob: (id) => request(`/api/jobs/${id}`, { method: 'DELETE' }),
  getProfile: () => request('/api/profile'),
  saveProfile: (profile) =>
    request('/api/profile', {
      method: 'PUT',
      headers: JSON_HEADERS,
      body: JSON.stringify(profile),
    }),
  getResume: () => request('/api/resume'),
  saveResume: (tex) =>
    request('/api/resume', {
      method: 'PUT',
      headers: JSON_HEADERS,
      body: JSON.stringify({ tex }),
    }),
  compileResume: () =>
    request('/api/resume/compile', {
      method: 'POST',
      headers: JSON_HEADERS,
    }),
  parseResume: (tex, useAi = false) =>
    request('/api/resume/parse', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify({ tex, use_ai: useAi }),
    }),
}
