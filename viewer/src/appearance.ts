// SPDX-License-Identifier: Apache-2.0
/**
 * Whether the viewer is drawn dark or light: as the scope's `viewer.appearance` says, and -- while that is `auto`, or
 * nobody has said yet -- as the system is, changing with it. It is written on the viewer's element as `data-look`,
 * which `styles/values.css` reads. A colour a page sets around the viewer wins over either.
 */
import { VIEWER_APPEARANCES, type ViewerAppearance } from './protocol.generated'

/** The setting's path in config.toml, as the settings panel's answers name it. */
export const APPEARANCE_PATH = 'viewer.appearance'
const LIGHT = '(prefers-color-scheme: light)'

export interface AppearanceHandle {
  /** What was chosen. An older server says nothing, and the look stays as it was. */
  choose(choice: unknown): void
  destroy(): void
}

const isChoice = (value: unknown): value is ViewerAppearance => VIEWER_APPEARANCES.includes(value as ViewerAppearance)

export function createAppearance(el: HTMLElement): AppearanceHandle {
  // jsdom and old browsers have none: dark then.
  const system = typeof window.matchMedia === 'function' ? window.matchMedia(LIGHT) : null
  let chosen: ViewerAppearance = 'auto'

  function paint(): void {
    el.dataset.look = chosen !== 'auto' ? chosen : system?.matches ? 'light' : 'dark'
  }
  system?.addEventListener('change', paint)
  paint()

  return {
    choose(choice) {
      if (!isChoice(choice)) return
      chosen = choice
      paint()
    },
    destroy: () => system?.removeEventListener('change', paint),
  }
}
