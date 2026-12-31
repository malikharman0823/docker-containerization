const API_URL =
  import.meta.env.VITE_API_URL || "http://localhost:8000";



  async function request(path, method = 'GET', body) {
  let response
  try {
    response = await fetch(API_URL + path, {
      method,
      headers: body && { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  } catch {
    throw new Error('Cannot reach the backend. Check your connection and refresh.')
  }
  if (response.status === 204) return
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = Array.isArray(data?.detail) ? data.detail[0]?.msg : data?.detail
    const error = new Error(detail || `Backend request failed (HTTP ${response.status}).`)
    error.status = response.status
    throw error
  }
  if (data === null) throw new Error('Expected JSON from the backend. Check the API URL.')
  return data
}

export const api = {
  health: () => request('/health'),
  model: () => request('/model/health'),
  current: () => request('/sessions/current'),
  sessions: () => request('/sessions'),
  create: () => request('/sessions', 'POST', {}),
  rename: (id, title) => request(`/sessions/${id}`, 'PATCH', { title }),
  remove: id => request(`/sessions/${id}`, 'DELETE'),
  messages: id => request(`/sessions/${id}/messages`),
  send: (id, message) => request(`/sessions/${id}/chat`, 'POST', { message }),
  edit: (id, content) => request(`/messages/${id}`, 'PATCH', { content }),
  deleteMessage: id => request(`/messages/${id}`, 'DELETE'),
}
