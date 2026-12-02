const GENERIC = 'Something went wrong. Please try again.'

/** The backend's error message if it sent one (FastAPI: a string, or a list of {msg} for 422), else a generic one. */
export function apiError(error: unknown): string {
  if (!error || typeof error !== 'object' || !('data' in error)) return GENERIC
  const detail = (error as { data?: { detail?: unknown } }).data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item: unknown) => (item && typeof item === 'object' && 'msg' in item ? String(item.msg) : ''))
      .filter(Boolean)
    if (messages.length) return messages.join('. ')
  }
  return GENERIC
}
