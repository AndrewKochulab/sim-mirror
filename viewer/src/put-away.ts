// SPDX-License-Identifier: Apache-2.0
/**
 * What a person put away for good: a note about this browser is not said again on the next page, while one about a device
 * is said again there, since a device may have changed. Kept in the browser where it lets a page keep anything.
 */
import type { PutAway } from './note'

const KEY = 'sim-mirror:put-away'
/** Keys that begin so are about the browser. */
export const OF_THIS_BROWSER = 'browser:'

export function createPutAway(storage: () => Storage = () => localStorage): PutAway {
  const kept = new Set<string>()
  try {
    for (const key of (storage().getItem(KEY) ?? '').split(' ')) if (key) kept.add(key)
  } catch {
    // A page that may keep nothing remembers until it is left.
  }
  return {
    has: (key) => kept.has(key),
    add(key) {
      kept.add(key)
      try {
        storage().setItem(KEY, [...kept].filter((one) => one.startsWith(OF_THIS_BROWSER)).join(' '))
      } catch {
        // As above.
      }
    },
  }
}
