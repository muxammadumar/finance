import { describe, expect, it } from 'vitest'
import { apiError } from '../app/utils/apiError'
import { createLatest } from '../app/utils/latest'

describe('createLatest', () => {
  it('lets only the newest request apply its result', () => {
    const latest = createLatest()
    const first = latest.next()
    const second = latest.next()

    expect(first()).toBe(false)
    expect(second()).toBe(true)
  })
})

describe('apiError', () => {
  it('passes the backend message through', () => {
    expect(apiError({ data: { detail: 'Unknown account' } })).toBe('Unknown account')
  })

  it('reads FastAPI validation errors (a list)', () => {
    const error = { data: { detail: [{ msg: 'Input should be greater than 0' }, { msg: 'Field required' }] } }
    expect(apiError(error)).toBe('Input should be greater than 0. Field required')
  })

  it('falls back to a generic message', () => {
    expect(apiError(new Error('boom'))).toBe('Something went wrong. Please try again.')
    expect(apiError({ data: { detail: [{}] } })).toBe('Something went wrong. Please try again.')
  })
})
