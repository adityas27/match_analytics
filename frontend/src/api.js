const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api/v1/football')
  .replace(/\/+$/, '')

export async function fetchApi(path, { signal } = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, { signal })
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      const body = await response.json()
      message = body.detail || JSON.stringify(body)
    } catch {
      // Keep the HTTP status when the server does not return JSON.
    }
    throw new Error(message)
  }
  return response.json()
}
