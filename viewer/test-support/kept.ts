// SPDX-License-Identifier: Apache-2.0
/** Films and pictures that were kept, for the tests of the list and the look at one. */
import type { Recording, RecordingFile } from '../src/protocol.generated'

export const FILE: RecordingFile = { name: 'f1.mp4', path: '/r/f1.mp4', format: 'mp4', bytes: 4_300_000, width: 900, height: 1952 }

/** A film; what a server older than a field leaves out is given as undefined. */
export const film = (more: { [Field in keyof Recording]?: Recording[Field] | undefined } = {}): Recording => ({
  id: 'f1', kind: 'film', title: 'Share a list', by: 'person', small: 'f1.small.jpg', device: 'Test iPhone',
  started_at: '2026-06-10T09:00:00Z', duration_ms: 42_000, notes: [], capture: null, files: [FILE], ...more,
} as Recording)

export const picture = (more: Parameters<typeof film>[0] = {}): Recording => film({
  id: 'p1', kind: 'picture', title: 'Weekend', small: 'p1.png', duration_ms: 0,
  files: [{ name: 'p1.png', path: '/r/p1.png', format: 'png', bytes: 412_000, width: 1206, height: 2622 }], ...more,
})
