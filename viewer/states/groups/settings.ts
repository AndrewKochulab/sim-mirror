// SPDX-License-Identifier: Apache-2.0
/** The settings: each page of them, finding one, changing them, and what can be in the way. */
import type { Group, State } from '../state'
import { createSettings, SETTINGS } from '../settings'

/** The pages, by their sections. */
const PAGES = {
  general: 'General', connectors: 'How it connects', device: 'Simulators', real_devices: 'iPhone and iPad', android: 'Android',
  mac: 'Mac apps', stream: 'Picture', agent: 'Agents', perception: 'Reading the screen', build: 'Build and test',
  recording: 'Recordings', server: 'Server', security: 'Security',
}
const OPEN = 'Settings'
/** They were open before, so that their pages are known. */
const AGAIN = [OPEN, 'Close the settings', OPEN]

/** Settings that are read once, and then not. */
const then = (next: () => Promise<never>) => () => {
  const settings = createSettings()
  let read = 0
  return { ...settings, settings: () => (read++ ? next() : settings.settings()) }
}

export default {
  title: 'Settings',
  order: 100,
  states: [
    { id: 'set', title: 'Most used', press: [OPEN] },
    ...Object.entries(PAGES).map(([id, title]): State => ({ id: `set_${id}`, title, press: [OPEN, title] })),
    { id: 'setfind', title: 'Finding one', press: [OPEN, { into: 'Find a setting', type: 'width' }] },
    { id: 'setnone', title: 'Nothing found', press: [OPEN, { into: 'Find a setting', type: 'coupon' }] },
    {
      id: 'setch', title: 'Changed, not saved',
      press: [OPEN, PAGES.stream, { into: 'Pictures a second', type: '60' }, { into: 'At most this wide', type: '1200' }],
    },
    { id: 'setcode', title: 'It needs you at the terminal', press: [OPEN, PAGES.build, 'Agents may build and test', 'Save'] },
    {
      id: 'setcodebad', title: 'The wrong code',
      press: [OPEN, PAGES.build, 'Agents may build and test', 'Save', { into: 'The code', type: 'ABCDEFGHI' }, 'Confirm'],
    },
    { id: 'setbad', title: 'A value it does not take', press: [OPEN, PAGES.recording, { into: 'Kept in', type: 'Films' }, 'Save'] },
    {
      id: 'setro', title: 'You can only read them', press: [OPEN, PAGES.device],
      transport: () => createSettings({
        ...SETTINGS, access: 'read', notice: 'You can read them. To change them, open SimMirror with --settings.',
      }),
    },
    { id: 'setload', title: 'They are being read', press: AGAIN, transport: then(() => new Promise(() => undefined)) },
    { id: 'setfail', title: 'They could not be read', press: AGAIN, transport: then(() => Promise.reject(new Error('Failed to fetch'))) },
  ],
} satisfies Group
