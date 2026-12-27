// SPDX-License-Identifier: Apache-2.0
/** What is known of a recording wherever it is spoken of; what only the list of them says is beside it (`places/kept-words.ts`). */
import type { Recording, RecordingFile } from './protocol.generated'

/** A duration as minutes and seconds: 0:07, 12:30. */
export function elapsed(ms: number): string {
  const seconds = Math.max(0, Math.floor(ms / 1000))
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

/** Whether a file is the `pr` copy kept beside a recording: `<id>.pr.mp4`, as the server names it. */
export const isPrCopy = (recording: Recording, file: RecordingFile): boolean => file.name.startsWith(`${recording.id}.pr.`)

/** How a recording names a person at a viewer. */
export const PERSON = 'person'
