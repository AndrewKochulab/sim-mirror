// SPDX-License-Identifier: Apache-2.0
/** A real iPhone: what a person has to put right once, on it or here, and what it says until then. */
import type { ReasonCode, TouchSetup } from '../../src/protocol.generated'
import { EVERYTHING, ROBINS } from '../stand-in'
import type { Group, State } from '../state'

/** What a phone nobody can touch from here offers; it is turned in the hand (`MOST` in connectors/iphone/connector.py). */
const LOOKS = EVERYTHING.filter((one) => !one.startsWith('input_') && !['accessibility', 'rotate'].includes(one))

/** It is there, and touching it stands so. */
function stands(state: TouchSetup['state'], message = ''): Partial<State> {
  const signed = state === 'needs_team' || state === 'off' ? { team: null, team_from: null } : { team: 'ABCDE12345', team_from: 'project' as const }
  const setup = async (): Promise<TouchSetup> => ({ state, message, ...signed, last_error: null })
  return { device: ROBINS, connector: 'iphone', capabilities: LOOKS, transport: { touch: setup, setUpTouch: setup } }
}
/** It cannot be used at all, for this reason. */
const not = (code: ReasonCode): Partial<State> => ({ pinned: 'B1', refused: { code } })
/** It is there, and this is said over it. */
const but = (code: ReasonCode, more: Partial<State> = {}): Partial<State> =>
  ({ device: ROBINS, connector: 'iphone', fallback: { reason: 'It says why.', code }, ...more })

export default {
  title: 'A real iPhone',
  order: 50,
  states: [
    { id: 'real', title: 'It can be touched', device: ROBINS, connector: 'iphone', scene: { page: 'list' } },
    { id: 'offer', title: 'Not set up yet', ...stands('offer') },
    { id: 'setup', title: 'Setting it up', ...stands('offer'), press: ['Set up touch'] },
    { id: 'building', title: 'It is being built', ...stands('building'), press: ['See how far'] },
    { id: 'bgbuild', title: 'In the background', ...stands('building') },
    { id: 'needteam', title: 'No team yet', ...stands('needs_team', 'Choose the team that signs WebDriverAgent.') },
    { id: 'tfail', title: 'It did not start', ...stands('failed', 'The phone was locked while it started.') },
    { id: 'toff', title: 'Touching is off', ...stands('off', 'Real devices are only shown.') },
    {
      id: 'cable', title: 'The cable came out', connector: 'iphone',
      device: { ...ROBINS, state: 'stalled', reason: 'It is no longer on its cable', code: 'unplugged' },
    },
    { id: 'phlock', title: 'It is locked', ...not('locked') },
    { id: 'trust', title: 'It does not know this Mac', ...not('untrusted') },
    { id: 'devmode', title: 'Developer Mode is off', ...not('developer_mode_off') },
    { id: 'camask', title: 'macOS asks for the camera', ...but('camera_denied') },
    { id: 'devtrust', title: 'Trust yourself once', ...but('trust_developer', { capabilities: LOOKS }) },
    { id: 'uiauto', title: 'It does not allow touching', ...but('ui_automation_off', { capabilities: LOOKS }) },
    { id: 'wifi', title: 'Without a cable', ...but('wireless', { capabilities: LOOKS, device: { ...ROBINS, connection: 'network' } }) },
    {
      id: 'hand', title: 'You hold the phone', device: ROBINS, connector: 'iphone', scene: { page: 'list' },
      says: [{
        type: 'agent', id: 'a1', phase: 'intent', agent: { key: 'claude', title: 'Claude Code' },
        gesture: { kind: 'tap', duration_ms: 80, points: [[0.3, 0.3]] }, label: 'Tapping “Tomatoes”', caption: '', lead_ms: 250,
        pointer: true,
      }],
    },
  ],
} satisfies Group
