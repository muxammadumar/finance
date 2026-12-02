/**
 * Ticketing for requests that can overlap: take a ticket before the request,
 * apply its result only while the ticket is still the newest.
 */
export function createLatest(): { next: () => () => boolean } {
  let newest = 0
  return {
    next() {
      const id = ++newest
      return () => id === newest
    },
  }
}
