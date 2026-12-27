// SPDX-License-Identifier: Apache-2.0
/** An agent works on it: what two of them want, and where one went. */
import { about } from '../stand-in'
import type { Group } from '../state'

export default {
  title: 'An agent works on it',
  order: 70,
  states: [
    {
      id: 'agasks', title: 'Two agents want it', scene: { page: 'list' },
      says: [{
        type: 'notice', reason: 'Codex wants this device too.', code: 'agent_waits', about: about({ agent: 'Claude Code', other: 'Codex' }),
      }],
    },
    {
      id: 'agmoved', title: 'It went to another device', scene: { page: 'list' },
      says: [{
        type: 'notice', reason: 'Claude Code works on Pixel 10 now.', code: 'agent_moved',
        about: about({ agent: 'Claude Code', device: 'Pixel 10', udid: 'C1' }),
      }],
    },
  ],
} satisfies Group
