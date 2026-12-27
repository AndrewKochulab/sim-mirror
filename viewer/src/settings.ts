// SPDX-License-Identifier: Apache-2.0
/** The settings as the viewer has them: a panel (`settings-panel.ts`) that is loaded the first time it is opened. */
import { loadPlaces } from './load-places'
import type { SettingsPanel, SettingsPanelOptions } from './settings-panel'

export function createSettings(options: SettingsPanelOptions): SettingsPanel {
  let panel: SettingsPanel | null = null
  // Which opening is being loaded for; closing, or pressing again, takes it back.
  let coming: symbol | null = null

  async function first(open: (panel: SettingsPanel) => Promise<void>): Promise<void> {
    const mine = coming = Symbol()
    try {
      const { createSettingsPanel } = await loadPlaces(options.root)
      if (coming !== mine) return
      panel = createSettingsPanel(options)
    } catch {
      if (coming !== mine) return
      options.tell('The settings could not be loaded. Load the page again.')
    }
    coming = null
    if (panel) await open(panel)
  }

  return {
    get isOpen() {
      return panel?.isOpen ?? false
    },
    async toggle(from) {
      if (panel) return panel.toggle(from)
      if (coming) coming = null
      else await first((loaded) => loaded.toggle(from))
    },
    show: (section) => (panel ? panel.show(section) : first((loaded) => loaded.show(section))),
    close() {
      coming = null
      panel?.close()
    },
    destroy() {
      coming = null
      panel?.destroy()
    },
  }
}
