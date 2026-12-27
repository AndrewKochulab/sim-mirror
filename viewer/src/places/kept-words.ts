// SPDX-License-Identifier: Apache-2.0
/** How a film or a picture that was kept is called and measured, in the list and in the look at one. */
import { isPrCopy, PERSON } from '../kept'
import type { Recording, RecordingFile } from '../protocol.generated'

/** A file's size as a person reads it. */
export function sizeOf(bytes: number): string {
  return bytes >= 1_000_000 ? `${(bytes / 1_000_000).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1000))} KB`
}

/** An older server says of nothing what it is: all it lists are films. */
export const isPicture = (one: Recording): boolean => one.kind === 'picture'

/** What it was called, or what it is of. */
export const titleOf = (one: Recording): string => one.title || `${one.device}, ${isPicture(one) ? 'the screen' : 'recorded'}`

/** Who made it, where that is not simply a person at a viewer. */
export const makerOf = (one: Recording): string | null => (one.by && one.by !== PERSON ? one.by : null)

const DAY_MS = 86_400_000
const JUST_MS = 60_000

/** When it was made, as somebody would say it. */
export function whenOf(one: Recording, now: number): string {
  const at = new Date(one.started_at)
  if (Number.isNaN(at.getTime())) return ''
  const ended = at.getTime() + one.duration_ms
  if (now - ended < JUST_MS) return 'Just now'
  const midnight = new Date(now).setHours(0, 0, 0, 0)
  const time = at.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
  if (at.getTime() >= midnight) return `Today, ${time}`
  if (at.getTime() >= midnight - DAY_MS) return `Yesterday, ${time}`
  const year = at.getFullYear() === new Date(now).getFullYear() ? {} : { year: 'numeric' as const }
  return `${at.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', ...year })}, ${time}`
}

/** What a file is, in a word or two: `MP4`, or `MP4 for a pull request`. */
export const kindOf = (one: Recording, file: RecordingFile): string =>
  `${file.format.toUpperCase()}${isPrCopy(one, file) ? ' for a pull request' : ''}`

/** How large it is, in pixels where they are known, and to save. */
export const measuresOf = (file: RecordingFile): string =>
  `${file.width > 0 ? `${file.width} × ${file.height}, ` : ''}${sizeOf(file.bytes)}`
