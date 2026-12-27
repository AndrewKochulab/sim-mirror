// SPDX-License-Identifier: Apache-2.0
/** Your hand on it: what a person does on the screen, and the mark it leaves for a moment. */
import type { ClientInput, ReasonCode } from '../../src/protocol.generated'
import { ROBINS } from '../stand-in'
import type { Group } from '../state'

const refused = (code: ReasonCode) => ({ type: 'input_refused', reason: 'It was not taken.', code })

const finger = (phase: 'down' | 'move' | 'up', nx: number, ny: number): ClientInput => ({ type: 'touch', phase, nx, ny })
const fingers = (phase: 'down' | 'move' | 'up', apart: number): ClientInput => ({
  type: 'multi_touch', phase, fingers: [{ nx: 0.5 - apart, ny: 0.5 }, { nx: 0.5 + apart, ny: 0.5 }],
})

export default {
  title: 'Your hand on it',
  order: 20,
  states: [
    { id: 'kbd', title: 'Its keyboard', scene: { page: 'list', over: 'keyboard', typed: 'Oran' } },
    {
      id: 'swiped', title: 'A swipe', hand: [finger('down', 0.5, 0.7), finger('move', 0.5, 0.5), finger('up', 0.5, 0.3)],
      scene: {
        page: 'list', scrolled: 120,
        rows: ['Oat milk', 'Tomatoes', 'Coffee', 'Bread', 'Olive oil', 'Rice', 'Apples', 'Butter', 'Eggs', 'Honey', 'Tea'],
      },
    },
    {
      id: 'pinched', title: 'Two fingers', scene: { page: 'shops', zoom: 1.8 },
      hand: [fingers('down', 0.05), fingers('move', 0.15), fingers('up', 0.22)],
    },
    {
      id: 'pinchno', title: 'It takes one finger only', device: ROBINS, scene: { page: 'shops' },
      says: [refused('one_finger')],
    },
    { id: 'held1', title: 'Pressing long', scene: { page: 'list', over: 'menu' } },
    { id: 'pasteask', title: 'It asks before a paste', scene: { page: 'list', over: 'paste' } },
    { id: 'typeno', title: 'It did not take the text', device: ROBINS, scene: { page: 'list' }, says: [refused('text_refused')] },
    { id: 'touchno', title: 'Presses do not arrive', scene: { page: 'list' }, says: [refused('presses_lost')] },
  ],
} satisfies Group
