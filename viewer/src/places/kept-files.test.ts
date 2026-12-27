// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { film, FILE, picture } from '../../test-support/kept'
import { CLOCK, flush } from '../../test-support/viewer-harness'
import { TransportError } from '../http-transport'
import { lucideSvg } from '../icons'
import { createToast } from '../toast'
import type { KeptCalls } from '../transport'
import { createKeptFiles, type KeptFilesOptions } from './kept-files'

const GONE = new TransportError('it is not there any more', 404)

function made(calls: Partial<KeptCalls> = {}, more: Partial<KeptFilesOptions> = {}) {
  const all: KeptCalls = {
    list: vi.fn(), delete: vi.fn(async () => undefined), bringBack: vi.fn(async () => undefined), copy: vi.fn(async () => film()),
    show: vi.fn(async () => undefined), ...calls,
  }
  const file = vi.fn(async (_name: string) => new Blob(['movie']))
  const save = vi.fn()
  const onChange = vi.fn()
  const files = createKeptFiles({ calls: all, file, save, onChange, toast: createToast(document.body, lucideSvg), ...more })
  const toast = document.querySelector<HTMLElement>('.smv-toast')!
  /** What stands with a way back, in turn. */
  const undos = () => [...document.querySelectorAll<HTMLElement>('.smv-toast')].filter((one) => one !== toast)
  return { files, calls: all, file, save, onChange, toast, undos, says: () => [toast.textContent, toast.dataset.tone] }
}

beforeEach(() => {
  vi.useFakeTimers(CLOCK)
})
afterEach(() => {
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('what is done with one that was kept', () => {
  it('is saved where the browser keeps what it downloads', async () => {
    const { files, says } = made({}, { save: undefined })
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:f1'), revokeObjectURL: vi.fn() }))
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    await files.save(FILE)
    const link = click.mock.contexts[0] as HTMLAnchorElement
    expect([link.download, link.href, says()]).toEqual(['f1.mp4', 'blob:f1', ['Saved to your downloads', '']])
    expect(URL.revokeObjectURL).not.toHaveBeenCalled()
    vi.advanceTimersByTime(60_000)
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:f1')
  })

  it('is said to be gone when its file is not on the disk any more, and the list is read again', async () => {
    const { files, save, says, onChange } = made({ delete: vi.fn(async () => { throw GONE }) }, { file: vi.fn(async () => { throw GONE }) })
    await files.save(FILE)
    expect([says(), onChange.mock.calls.length, save.mock.calls.length]).toEqual([['It is gone already', 'bad'], 1, 0])
    await files.delete(film())
    expect([says(), onChange.mock.calls.length]).toEqual([['It is gone already', 'bad'], 2])
  })

  it('is deleted with a way back for as long as the server keeps it', async () => {
    const { files, calls, undos, says, onChange } = made({ bringBack: vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error('')) })
    await files.delete(film())
    expect([calls.delete, onChange]).toSatisfy((all: ReturnType<typeof vi.fn>[]) => all.every((one) => one.mock.calls.length === 1))
    expect(undos().map((one) => one.textContent)).toEqual(['Deleted “Share a list”Undo'])
    undos()[0].querySelector('button')!.click()
    await flush()
    expect(calls.bringBack).toHaveBeenCalledExactlyOnceWith('f1')
    expect([undos().length, onChange.mock.calls.length]).toEqual([0, 2])
    await files.delete(film())
    undos()[0].querySelector('button')!.click()
    await flush()
    expect(says()).toEqual(['Share a list could not be brought back.', 'bad'])
    await files.delete(film())
    vi.advanceTimersByTime(9999)
    expect(undos().length).toBe(1)
    vi.advanceTimersByTime(1)
    expect(undos().length).toBe(0)
  })

  it('can still be brought back when another is deleted, or saved, after it', async () => {
    const { files, calls, undos, says } = made()
    await files.delete(film())
    vi.advanceTimersByTime(4000)
    await files.delete(picture())
    await files.save(FILE)
    expect([undos().length, says()[0]]).toEqual([2, 'Saved to your downloads'])
    undos()[0].querySelector('button')!.click()
    undos()[0].querySelector('button')!.click()
    await flush()
    expect(vi.mocked(calls.bringBack).mock.calls).toEqual([['f1'], [picture().id]])
    // Each has its own ten seconds.
    await files.delete(film())
    vi.advanceTimersByTime(4000)
    await files.delete(picture())
    vi.advanceTimersByTime(6000)
    expect(undos().map((one) => one.querySelector('span')!.textContent)).toEqual([`Deleted “${picture().title}”`])
  })

  it('is shown in the Finder, or says that it was not', async () => {
    const { files, says } = made({ show: vi.fn().mockResolvedValueOnce({}).mockRejectedValueOnce(new Error('')) })
    await files.show(film())
    expect(says()).toEqual(['It is open in the Finder', ''])
    await files.show(film())
    expect(says()).toEqual(['The Finder did not open it.', 'bad'])
  })

  it('has a small copy made, and answers the film with it', async () => {
    const { files, says, onChange } = made({ copy: vi.fn().mockResolvedValueOnce(film({ title: 'With a copy' })).mockRejectedValueOnce(new Error('ffmpeg stopped')) })
    expect((await files.small(film()))!.title).toBe('With a copy')
    expect([says(), onChange.mock.calls.length]).toEqual([['It is there', ''], 1])
    expect(await files.small(film())).toBeNull()
    expect(says()).toEqual(['ffmpeg stopped', 'bad'])
  })

  it('is copied as a picture, where the page may', async () => {
    const { files, says, file } = made()
    const write = vi.fn(async (_items: unknown[]) => undefined)
    vi.stubGlobal('ClipboardItem', class { constructor(readonly of: Record<string, Promise<Blob>>) {} })
    vi.stubGlobal('navigator', { clipboard: { write } })
    await files.copyPicture(picture())
    expect([write.mock.calls.length, file.mock.calls, says()]).toEqual([1, [['p1.png']], ['Copied', '']])
    vi.stubGlobal('navigator', {})
    await files.copyPicture(picture())
    expect(says()[1]).toBe('bad')
  })
})
