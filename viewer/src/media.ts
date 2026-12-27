// SPDX-License-Identifier: Apache-2.0
/**
 * Whether something is so of the system or its screen, now and each time that changes. jsdom and old browsers cannot say:
 * then it is not.
 */

export interface MediaWatch {
  readonly matches: boolean
  destroy(): void
}

export function watchMedia(query: string, changed: () => void): MediaWatch {
  const system = typeof window.matchMedia === 'function' ? window.matchMedia(query) : null
  system?.addEventListener('change', changed)
  return {
    get matches() {
      return system?.matches ?? false
    },
    destroy: () => system?.removeEventListener('change', changed),
  }
}
