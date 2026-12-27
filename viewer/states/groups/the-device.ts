// SPDX-License-Identifier: Apache-2.0
/** The device: a simulator that is there, in every way it can lie and look. */
import type { Group } from '../state'

const screenOf = (w: number, h: number, scale: number) => ({ points: { w, h }, pixels: { w: w * scale, h: h * scale }, scale })
const IPAD = { udid: 'A3', name: 'iPad mini', buttons: ['home', 'lock'], screen: screenOf(744, 1133, 2) } as const

export default {
  title: 'The device',
  order: 10,
  states: [
    { id: 'ready', title: 'A simulator' },
    { id: 'ondark', title: 'Dark', device: { appearance: 'dark' }, scene: { page: 'list' } },
    { id: 'large', title: 'Very large text', scene: { page: 'list', letters: 1.5 } },
    { id: 'side', title: 'Turned sideways', device: { screen: screenOf(874, 402, 3) }, scene: { page: 'list' } },
    { id: 'homes', title: 'Its Home screen', scene: { page: 'home' } },
    { id: 'locked', title: 'Locked', scene: { page: 'lock' } },
    { id: 'ipad', title: 'An iPad', device: { ...IPAD, buttons: [...IPAD.buttons] }, scene: { shell: 'ipad', page: 'list' } },
    {
      id: 'ipads', title: 'An iPad, sideways', scene: { shell: 'ipad', page: 'list' },
      device: { ...IPAD, buttons: [...IPAD.buttons], screen: screenOf(1133, 744, 2) },
    },
    { id: 'perm', title: 'The app asks for something', scene: { page: 'shops', over: 'ask' } },
    { id: 'demo', title: 'For a demo', scene: { page: 'list', demo: true } },
    { id: 'plain', title: 'Only the device' },
    { id: 'bigger', title: 'Bigger than the window', only: ['wide'], press: ['Make it bigger'] },
  ],
} satisfies Group
