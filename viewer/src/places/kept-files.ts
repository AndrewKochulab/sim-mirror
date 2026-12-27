// SPDX-License-Identifier: Apache-2.0
/**
 * What is done with a film or a picture that was kept, from the list as from the look at one: save a file, copy a picture,
 * show it in the Finder, delete it with a way back, make a small copy. Each says what became of it. One that went
 * meanwhile -- another page deleted it -- is said to be gone, and the list is read again.
 */
import type { Recording, RecordingFile } from '../protocol.generated'
import type { Toast } from '../toast'
import type { KeptCalls } from '../transport'
import { titleOf } from './kept-words'
import { saveFile } from './save-file'

/** How long what was deleted can be brought back, as the server keeps it. */
const BACK_FOR_MS = 10_000
const NOT_FOUND = 404

export type Offer = 'delete' | 'copy' | 'show'

export interface KeptFilesOptions {
  /** The calls about what is kept; without them only a file can be saved and a picture copied. */
  calls?: KeptCalls
  file(name: string): Promise<Blob>
  toast: Toast
  /** What is kept is not what it was. */
  onChange(): void
  save?(file: Blob, name: string): void
}

export interface KeptFiles {
  file(name: string): Promise<Blob>
  save(file: RecordingFile): Promise<void>
  /** Put a picture where a paste finds it. */
  copyPicture(one: Recording): Promise<void>
  show(one: Recording): Promise<void>
  delete(one: Recording): Promise<void>
  /** Make the small copy of a film, answering the film with it; null when it could not be made. */
  small(one: Recording): Promise<Recording | null>
}

export function createKeptFiles({ calls, file, toast, onChange, save = saveFile }: KeptFilesOptions): KeptFiles {
  const done = (title: string) => toast.tell({ title })

  function failed(error: unknown, otherwise: string): void {
    const gone = (error as { status?: number }).status === NOT_FOUND
    toast.tell({ title: gone ? 'It is gone already' : (error as Error).message || otherwise, icon: 'failed', tone: 'bad' })
    if (gone) onChange()
  }

  /** Do one thing, and say when it could not be done. */
  async function doing<T>(work: () => Promise<T>, otherwise: string): Promise<T | null> {
    try {
      return await work()
    } catch (error) {
      failed(error, otherwise)
      return null
    }
  }

  async function back(one: Recording): Promise<void> {
    await doing(() => calls!.bringBack(one.id), `${titleOf(one)} could not be brought back.`)
    onChange()
  }

  return {
    file,
    save: async ({ name }) => {
      const read = await doing(() => file(name), 'It could not be saved.')
      if (!read) return
      save(read, name)
      done('Saved to your downloads')
    },
    copyPicture: async ({ files: [{ name }] }) => {
      // Read while it is copied: a browser lets a page copy only in the press itself.
      const copied = await doing(
        async () => {
          await navigator.clipboard.write([new ClipboardItem({ 'image/png': file(name) })])
          return true
        }, 'This page may not copy.')
      if (copied) done('Copied')
    },
    show: async (one) => {
      if (await doing(() => calls!.show(one.id), 'The Finder did not open it.') !== null) done('It is open in the Finder')
    },
    delete: async (one) => {
      if (await doing(() => calls!.delete(one.id), 'It could not be deleted.') === null) return
      const way = { label: 'Undo', press: () => void back(one) }
      toast.tell({ title: `Deleted “${titleOf(one)}”`, way, forMs: BACK_FOR_MS, stays: true })
      onChange()
    },
    small: async (one) => {
      const made = await doing(() => calls!.copy(one.id), 'The small copy could not be made.')
      if (!made) return null
      done('It is there')
      onChange()
      return made
    },
  }
}
