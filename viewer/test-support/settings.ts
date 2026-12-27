// SPDX-License-Identifier: Apache-2.0
/** A scope's settings as the server answers them, trimmed to a setting of each kind, for the panel's tests. */
import type { SettingEntry, SettingsSection, SettingsView } from '../src/protocol.generated'

export function entry(path: string, overrides: Partial<SettingEntry> = {}): SettingEntry {
  return {
    path,
    section: path.includes('.') ? path.split('.')[0] : '',
    doc: `What ${path} does.`,
    rule: { kind: 'flag' },
    value: true,
    default: true,
    origin: { layer: 'default', detail: null },
    effect: 'live',
    reach: 'scope',
    sensitive: false,
    locked: null,
    command: `sim-mirror config set ${path} <value> --scope demo`,
    said: `The ${path.split('.').pop()!.replaceAll('_', ' ')}`,
    hint: '',
    unit: '',
    common: null,
    names: [],
    ...overrides,
  }
}

export const section = (id: string, title: string, more: Partial<SettingsSection> = {}): SettingsSection =>
  ({ id, title, doc: '', said: title, under: null, ...more })

/** The same as a server of 3.14 answers it: names and documents, and no plain words. */
export function older(view: SettingsView): SettingsView {
  const without = <T extends object>(whole: T, ...keys: (keyof T)[]) =>
    Object.fromEntries(Object.entries(whole).filter(([key]) => !keys.includes(key as keyof T))) as T
  return {
    ...view,
    sections: view.sections.map((one) => without(one, 'said', 'under')),
    settings: view.settings.map((one) => without(one, 'said', 'hint', 'unit', 'common', 'names')),
  }
}

export function settingsView(overrides: Partial<SettingsView> = {}): SettingsView {
  return {
    scope: 'demo',
    access: 'write',
    notice: null,
    sections: [
      section('', 'General'),
      section('stream', 'Stream', { said: 'Picture', doc: 'How the screen is sent to a viewer.' }),
      section('server', 'Server'),
    ],
    settings: [
      entry('enabled'),
      entry('stream.fps', { rule: { kind: 'whole', low: 5, high: 60 }, value: 30, default: 30,
        said: 'Pictures a second', unit: 'pictures a second', common: 1,
        origin: { layer: 'scope', detail: '[scopes."demo"]' } }),
      entry('stream.encoding', { rule: { kind: 'choice', options: ['auto', 'jpeg', 'h264'] }, value: 'auto',
        default: 'auto', effect: 'next_connection', origin: { layer: 'file', detail: 'config.toml' },
        hint: 'By itself takes H.264 where it can',
        names: [{ value: 'auto', said: 'By itself' }, { value: 'jpeg', said: 'Single pictures' }] }),
      entry('stream.quality', { rule: { kind: 'whole', low: 30, high: 100 }, value: 60, default: 75,
        origin: { layer: 'environment', detail: 'SIM_MIRROR_STREAM_QUALITY' },
        locked: "Set by SIM_MIRROR_STREAM_QUALITY in the daemon's environment, which config.toml cannot override: change it there." }),
      entry('server.port', { rule: { kind: 'whole', low: 1024, high: 65535 }, value: 7466, default: 7466,
        reach: 'global', effect: 'restart', sensitive: true, command: 'sim-mirror config set server.port <value>' }),
    ],
    ...overrides,
  }
}
