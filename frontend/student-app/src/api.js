/*
 * Owner:     Perry Johnson
 * Branch:    perry/student-api-integration
 * What:      Small wrapper around the DNE backend API (Muddabir). No mock data.
 * Needs:     Backend on VITE_API_URL (default: port 8000 on the host that served this page).
 */
const DEFAULT_API_URL = typeof window !== 'undefined' && window.location && window.location.hostname
  ? `${window.location.protocol}//${window.location.hostname}:8000`
  : 'http://localhost:8000'
const API_URL = ((typeof import.meta !== 'undefined' && import.meta.env && import.meta.env.VITE_API_URL) || DEFAULT_API_URL).replace(/\/$/, '')

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message)
    this.status = status
    this.code = code
  }
}

async function request(method, path, body) {
  let response
  try {
    response = await fetch(API_URL + path, {
      method,
      headers: { Accept: 'application/json', ...(body ? { 'Content-Type': 'application/json' } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new ApiError(0, 'backend_unreachable', `Cannot reach the DNE backend at ${API_URL}. Is it running?`)
  }
  let data = null
  try { data = await response.json() } catch { /* empty body */ }
  if (!response.ok) {
    const message = (data && (data.detail || data.error)) || `Request failed (${response.status})`
    throw new ApiError(response.status, (data && data.error) || 'error', typeof message === 'string' ? message : 'Request failed')
  }
  return data
}

export const api = {
  listStudents: () => request('GET', '/api/students'),
  listAssignments: (student) => request('GET', `/api/assignments?student=${encodeURIComponent(student)}`),
  createAttempt: (assignmentId) => request('POST', '/api/attempts', { assignment_id: assignmentId }),
  getStatus: (attemptId) => request('GET', `/api/attempts/${attemptId}/status`),
  launch: (attemptId) => request('POST', `/api/attempts/${attemptId}/launch`),
  reset: (attemptId) => request('POST', `/api/attempts/${attemptId}/reset`),
  stop: (attemptId) => request('POST', `/api/attempts/${attemptId}/stop`),
  submitDiagnosis: (attemptId, rootCause, fixApplied) =>
    request('POST', `/api/attempts/${attemptId}/submit`, { root_cause: rootCause, fix_applied: fixApplied }),
  validate: (attemptId) => request('POST', `/api/attempts/${attemptId}/validate`),
}
