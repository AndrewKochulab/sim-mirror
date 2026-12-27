// SPDX-License-Identifier: Apache-2.0
/** Its menus: each open at the button it belongs to. */
import type { Group } from '../state'

export default {
  title: 'Its menus',
  order: 30,
  states: [
    { id: 'mpick', title: 'Choosing a device', press: [['Open another device', 'Which device']] },
    {
      id: 'looking', title: 'Looking for devices', press: [['Open another device', 'Which device']],
      transport: { devices: () => new Promise(() => undefined) },
    },
    { id: 'mlook', title: 'How it looks', only: ['wide'], scene: { page: 'list' }, press: ['How it looks'] },
    {
      id: 'mplace', title: 'Where it is', only: ['wide'], scene: { page: 'shops' },
      press: ['Where it is', 'Warsaw', 'Close', 'Where it is'],
    },
    { id: 'msize', title: 'How it is recorded', press: ['How it is recorded', 'Both', 'How it is recorded: both'] },
    { id: 'mmore', title: 'Everything else', press: ['More'] },
  ],
} satisfies Group
