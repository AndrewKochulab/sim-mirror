// SPDX-License-Identifier: Apache-2.0
/** When it is not there: each reason a device cannot be seen or touched, in its place or over it, with a way on. */
import type { ReasonCode } from '../../src/protocol.generated'
import { TransportError } from '../../src/http-transport'
import { about, EVERYTHING } from '../stand-in'
import type { Group } from '../state'

const AIR = { udid: 'A2', name: 'iPhone Air', runtime: 'iOS 27.0' } as const
/** What a simulator can do without its helper: it is shown and not touched, and nothing turns it (`CAPABILITIES` in connectors/simctl/connector.py). */
const LOOKS = EVERYTHING.filter((one) => !one.startsWith('input_') && one !== 'rotate')
const notice = (code: ReasonCode, reason: string, app: string) => [{ type: 'notice', reason, code, about: about({ app }) }]

export default {
  title: 'When it is not there',
  order: 60,
  states: [
    { id: 'starting', title: 'It starts', device: { ...AIR, state: 'booting', since_ms: 4000 } },
    { id: 'stopped', title: 'Stopped', device: { ...AIR, state: 'stopped' } },
    { id: 'letgo', title: 'Let go', press: ['More', 'Let it go'] },
    { id: 'again', title: 'It lost the device', device: { state: 'stalled', reason: 'It stopped answering' } },
    { id: 'failed', title: 'It could not start', device: { ...AIR, state: 'failed', reason: 'The simulator ended while it started.' } },
    {
      id: 'only', title: 'You can only look', capabilities: LOOKS, connector: 'simctl',
      fallback: { reason: 'Neither the helper nor idb works with this Xcode.', code: null },
    },
    { id: 'nodev', title: 'No device at all', refused: 'There is no simulator.', devices: [] },
    { id: 'noopen', title: 'None is open', refused: { code: 'unchosen' } },
    { id: 'offline', title: 'SimMirror stopped', terminal: true, refused: new TypeError('Failed to fetch') },
    { id: 'usedlink', title: 'The link was used', terminal: true, refused: new TransportError('invalid or expired code', 401) },
    { id: 'first', title: 'The first time', refused: { code: 'first_time' } },
    { id: 'noxcode', title: 'Xcode is missing', refused: { code: 'no_xcode' } },
    { id: 'port', title: 'Something else answers', terminal: true, refused: new SyntaxError('Unexpected token <') },
    { id: 'heldby', title: 'Another program uses it', refused: { code: 'in_use' } },
    { id: 'full', title: 'Too many run already', pinned: AIR.udid, refused: { code: 'too_many', about: { count: 2 } } },
    { id: 'outside', title: 'Shut down somewhere else', device: { state: 'stopped', reason: 'It was shut down.', code: 'shut_down_elsewhere' } },
    { id: 'hidden', title: 'You looked elsewhere', left: true },
    { id: 'devoff', title: 'Switched off here', refused: { code: 'switched_off' } },
    { id: 'desk', title: 'Nobody is signed in', refused: { code: 'no_desktop' } },
    {
      id: 'oldh', title: 'A helper of another version', capabilities: LOOKS, scene: { page: 'list' },
      fallback: { reason: 'The helper is old. Build it again with `sim-mirror helper build`.', code: 'helper_version' },
    },
    { id: 'jpeg', title: 'Single pictures only', scene: { page: 'list' }, encodings: ['h264', 'jpeg'] },
    {
      id: 'crash', title: 'The app closed by itself', scene: { page: 'home' },
      says: notice('app_crashed', 'Index out of range, right after “Add”.', 'Groceries'),
    },
    {
      id: 'runfail', title: 'It did not get onto the device', scene: { page: 'home' },
      says: notice('app_not_installed', 'There is no room left on it.', 'Groceries'),
    },
  ],
} satisfies Group
