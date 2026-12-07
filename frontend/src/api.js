export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

let accessToken = null
let renewal = null
let endingSession = false

async function send(path, { method = 'GET', body, signal, token } = {}) {
  const headers = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`

  let response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      signal,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new ApiError('Could not reach the server. Try again.', 0)
  }
  if (response.status === 204) return null

  const payload = await response.json().catch(() => null)
  if (!response.ok || payload === null) {
    const detail = payload?.detail
    const message = Array.isArray(detail) ? detail[0]?.msg : detail
    throw new ApiError(
      typeof message === 'string' ? message : 'The API request failed. Try again.',
      response.status,
    )
  }
  return payload
}

export function restoreSession() {
  renewal ??= send('/auth/session', { method: 'POST' })
    .then((session) => {
      accessToken = session?.access_token ?? null
      return Boolean(accessToken)
    })
    .finally(() => {
      renewal = null
    })
  return renewal
}

export async function signIn(email, password) {
  const session = await send('/auth/login', { method: 'POST', body: { email, password } })
  accessToken = session.access_token
}

export async function signOut() {
  endingSession = true
  try {
    await renewal?.catch(() => {})
    await send('/auth/logout', { method: 'POST', token: accessToken })
    accessToken = null
  } finally {
    endingSession = false
  }
}

export async function request(path, options) {
  const token = accessToken
  try {
    return await send(path, { ...options, token })
  } catch (error) {
    if (error.status !== 401 || !token || endingSession || !accessToken) throw error
  }

  if (options?.signal?.aborted) throw new DOMException('Request aborted', 'AbortError')
  const renewed = accessToken !== token ? Boolean(accessToken) : await restoreSession()
  if (renewed) {
    try {
      return await send(path, { ...options, token: accessToken })
    } catch (error) {
      if (error.status !== 401) throw error
    }
  }
  accessToken = null
  window.dispatchEvent(new Event('relay:session-expired'))
  throw new ApiError('Your session expired. Sign in again.', 401)
}
