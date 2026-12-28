// SPDX-License-Identifier: Apache-2.0
/** Android and Mac: devices with other buttons, another frame, or none. */
import type { Device, TouchSetup } from '../../src/protocol.generated'
import type { Group } from '../state'
import { about, EVERYTHING } from '../stand-in'

const BUTTONS: Device['buttons'] = ['back', 'home', 'app_switch', 'lock', 'volume_down', 'volume_up']
const PIXEL: Partial<Device> = {
  udid: 'C1', name: 'Pixel 10', runtime: 'Android 16', kind: 'android', buttons: BUTTONS,
  screen: { points: { w: 412, h: 915 }, pixels: { w: 1080, h: 2400 }, scale: 2.625 },
}
const GALAXY: Partial<Device> = {
  ...PIXEL, udid: 'C2', name: 'Galaxy S25', runtime: 'Android 15', connection: 'usb',
}
const MAC: Partial<Device> = {
  udid: 'D1', name: 'Groceries for Mac', runtime: 'macOS 26', kind: 'mac', buttons: [],
  screen: { points: { w: 760, h: 500 }, pixels: { w: 1520, h: 1000 }, scale: 2 },
}
const OF_AN_APP = EVERYTHING.filter((one) => !['appearance', 'status_bar', 'location', 'accessibility', 'rotate', 'input_button',
  'input_multitouch'].includes(one))

/** It can be shown live: what does it is not here yet. */
const LIVE_IS_OFFERED = async (): Promise<TouchSetup> =>
  ({ state: 'offer', message: '', team: null, team_from: null, last_error: null })

export default {
  title: 'Android and Mac',
  order: 40,
  states: [
    { id: 'droid', title: 'An Android emulator', device: PIXEL, scene: { shell: 'android', page: 'list' } },
    { id: 'recents', title: 'Its recent apps', device: PIXEL, scene: { shell: 'android', page: 'recents' } },
    { id: 'vol', title: 'Changing the volume', device: PIXEL, scene: { shell: 'android', volume: 0.6 } },
    {
      id: 'slow', title: 'A phone without scrcpy', device: GALAXY, scene: { shell: 'android' }, connector: 'adb',
      capabilities: EVERYTHING.filter((one) => one !== 'stream_h264' && one !== 'input_multitouch'),
      transport: { touch: LIVE_IS_OFFERED, setUpTouch: LIVE_IS_OFFERED },
    },
    { id: 'adbauth', title: 'The phone asks first', pinned: 'C2', refused: { code: 'allow_debugging' } },
    { id: 'avd', title: 'An emulator that is not complete', pinned: 'C1', refused: { code: 'incomplete_system' } },
    {
      id: 'hang', title: 'The app does not answer', device: PIXEL, scene: { shell: 'android', page: 'list' },
      says: [{ type: 'notice', reason: 'It hangs.', code: 'app_hangs', about: about({ app: 'Groceries', count: 10 }) }],
    },
    {
      id: 'mac', title: 'A Mac app', scene: { shell: 'mac', page: 'list' }, connector: 'mac', capabilities: OF_AN_APP,
      device: { ...MAC, app_hierarchy: { name: 'Groceries', bundle_id: 'com.example.Groceries', sdk_version: '3.14.0' } },
    },
    {
      id: 'macperm', title: 'macOS does not allow it yet', scene: { shell: 'mac' }, connector: 'mac', capabilities: OF_AN_APP,
      device: { ...MAC, state: 'failed', reason: 'macOS keeps this window hidden from SimMirror. Allow screen recording for it.' },
    },
  ],
} satisfies Group
