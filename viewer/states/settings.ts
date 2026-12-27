// SPDX-License-Identifier: Apache-2.0
/**
 * A server's settings that are not there: every setting as a real one answers it (`settings.json`, written by
 * `scripts/gen_docs.py`), kept as they are changed, and refused as a server refuses them -- a path that is none, and what
 * a page may not decide alone without the code of the terminal.
 */
import { TransportError } from '../src/http-transport'
import type { SettingsRefusal, SettingsView } from '../src/protocol.generated'
import type { SimMirrorTransport } from '../src/transport'
import answer from './settings.json'

/** Every setting at its default, but the port: a variable sets that one. */
export const SETTINGS: SettingsView = {
  ...(answer as unknown as SettingsView),
  settings: (answer as unknown as SettingsView).settings.map((setting) => (setting.path !== 'server.port' ? setting : {
    ...setting, value: 7491, origin: { layer: 'environment', detail: 'SIM_MIRROR_SERVER_PORT' },
    locked: "Set by SIM_MIRROR_SERVER_PORT in the daemon's environment, which config.toml cannot override: change it there.",
  })),
}

export const CODE = 'ABCD-EFGH'
const TRIES = 5

const refused = (status: number, detail: string, more: Partial<SettingsRefusal>) =>
  new TransportError(detail, status, { detail, errors: [], confirmation: null, ...more })

export function createSettings(view: SettingsView = SETTINGS): Required<Pick<SimMirrorTransport, 'settings' | 'changeSettings'>> {
  let left = TRIES
  const of = (path: string) => view.settings.find((setting) => setting.path === path)!
  return {
    settings: async () => view,
    async changeSettings({ target, set, unset, confirmation }) {
      const errors = set.filter(({ path, value }) => {
        const { rule } = of(path)
        return rule.kind === 'text' && rule.format === 'path' && value !== '' && !String(value).startsWith('/')
      }).map(({ path }) => ({ path, message: `${path} must be an absolute path` }))
      if (errors.length) throw refused(422, errors[0].message, { errors })
      const alone = [...set.map(({ path }) => path), ...unset].filter((path) => of(path).sensitive)
      if (alone.length && confirmation !== CODE) {
        if (confirmation !== null) left -= 1
        throw refused(428, `Changing ${alone.join(', ')} needs a person at the terminal.`, { confirmation: {
          id: 'c1', summary: 'demo', command: 'sim-mirror settings confirm', expires_in_s: 300, tries_left: left,
        } })
      }
      view = { ...view, settings: view.settings.map((setting) => {
        const given = set.find(({ path }) => path === setting.path)
        if (given) return { ...setting, value: given.value, origin: { layer: target === 'all' ? 'file' : 'scope', detail: null } }
        return unset.includes(setting.path) ? { ...setting, value: setting.default, origin: { layer: 'default', detail: null } } : setting
      }) }
      return view
    },
  }
}
