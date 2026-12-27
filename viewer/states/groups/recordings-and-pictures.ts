// SPDX-License-Identifier: Apache-2.0
/** Recording the screen, or a part of it, what is said of the film, and the list of all that was kept. */
import type { Recording, RecordingState } from '../../src/protocol.generated'
import type { StoppedRecording } from '../../src/transport'
import { keptOf, listOf } from '../stand-in'
import type { Group, State } from '../state'

const under = (since: number): RecordingState => ({ id: 'r1', since_ms: since, by: 'person', max_ms: 300_000, part: null })
/** It has been recorded for so long. */
const recorded = (since: number): Partial<State> => ({ device: { recording: under(since) }, scene: { page: 'list' } })
/** It was recorded and stopped, and this came of it. */
const came = (of: Partial<StoppedRecording>): Partial<State> => ({
  scene: { page: 'list' }, press: ['Record', 'Stop recording'],
  transport: { stopRecording: async () => ({ ...keptOf()[0], started_at: new Date().toISOString(), ...of }) },
})
const LIST = 'Beside the device'
/** What the camera saw of a phone that sends its screen over the air. */
const SLOW: Recording['capture'] = { fps: 60, busiest_fps: 3, stutters: true, pictures: 126, longest_gap_ms: 900 }

export default {
  title: 'Recordings and pictures',
  order: 80,
  states: [
    { id: 'rec', title: 'Recording', ...recorded(12_000) },
    {
      id: 'recend', title: 'Making the film', ...recorded(42_000), press: [LIST, 'Stop recording'],
      transport: () => {
        let making = false
        return {
          stopRecording: async () => {
            making = true
            return { ...keptOf()[0], files: [], rendering: true }
          },
          kept: undefined,
          recordings: async () => listOf(keptOf(), making),
        }
      },
    },
    { id: 'recdone', title: 'It is there', ...came({}), press: [LIST, 'Record', 'Stop recording'] },
    { id: 'film', title: 'A film', scene: { page: 'list' }, press: [LIST, 'Look at Share a list'] },
    { id: 'pic', title: 'A picture', scene: { page: 'list' }, press: [LIST, 'Look at Weekend, dark'] },
    { id: 'saved', title: 'All that is kept', scene: { page: 'list' }, press: [LIST] },
    { id: 'nosaved', title: 'Nothing yet', press: [LIST], transport: { kept: undefined, recordings: async () => listOf([]) } },
    { id: 'region', title: 'Only a part of the screen', scene: { page: 'list' }, press: ['How it is recorded', 'Only a part of the screen'] },
    {
      id: 'regrec', title: 'That part is recorded', scene: { page: 'list' },
      device: { recording: { ...under(6000), part: { x: 0.76, y: 0.065, width: 0.2, height: 0.045 } } },
    },
    { id: 'stutter', title: 'It stutters', ...came({ capture: SLOW }) },
    { id: 'limit', title: 'It stopped by itself', ...came({ stopped_by_itself: true, duration_ms: 300_000 }) },
    {
      id: 'recno', title: 'No film', ...came({}),
      transport: { stopRecording: async () => { throw new Error('ffmpeg stopped; the raw recording is kept at /Users/robin/Movies/SimMirror/r1.raw') } },
    },
  ],
} satisfies Group
