// SPDX-License-Identifier: Apache-2.0
/** What a page that shows the viewer brings of its own: actions beside the viewer's, and what it is told of. */
import type { IconName } from './icons'
import type { Recording, RecordingFile } from './protocol.generated'

/** Who says who uses the device: the viewer, or the page around it in its own words. */
export type Usage = 'viewer' | 'host'

/** The film or the picture an action was pressed on. */
export interface PressedFile {
  recording: Recording
  /** Its first file: a film at its full size, or the picture. */
  file: RecordingFile
  read(): Promise<Blob>
}

/** Something the page can do. It stands behind the dots of the device, and behind those of each film and picture kept. */
export interface HostAction {
  /** Names it among the page's own. */
  id: string
  label: string
  icon?: IconName
  /** Told the file it was pressed on, or null behind the dots of the device. */
  run(pressed: PressedFile | null): void
}

/** A film or a picture made in this view, once it is kept. */
export interface SavedFile {
  id: string
  kind: 'film' | 'picture'
  /** Its first file's name, which the transport's `recordingFile` reads. */
  file: string
}
