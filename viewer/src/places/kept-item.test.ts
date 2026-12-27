// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { film, FILE, picture } from '../../test-support/kept'
import { flush } from '../../test-support/viewer-harness'
import { TransportError } from '../http-transport'
import { lucideSvg } from '../icons'
import { createLayers } from '../popover'
import type { Recording } from '../protocol.generated'
import type { KeptFiles, Offer } from './kept-files'
import { createKeptItem } from './kept-item'

const COPY = { ...FILE, name: 'f1.pr.mp4', bytes: 2_500_000, width: 450, height: 976 }
const GIF = { ...FILE, name: 'f1.gif', format: 'gif' as const }

function made(more: Partial<KeptFiles> = {}, offers: readonly Offer[] = ['delete', 'copy', 'show']) {
  const root = document.createElement('div')
  root.innerHTML = '<button type="button">Open</button>'
  document.body.append(root)
  const files: KeptFiles = {
    file: vi.fn(async () => new Blob(['movie'])), save: vi.fn(async () => undefined), copyPicture: vi.fn(async () => undefined),
    show: vi.fn(async () => undefined), delete: vi.fn(async () => undefined), small: vi.fn(async () => null), ...more,
  }
  const item = createKeptItem({ root, icon: lucideSvg, layers: createLayers(), files, offers: () => offers, now: () => Date.parse('2026-06-10T12:00:00Z') })
  const panel = root.querySelector<HTMLElement>('[role="dialog"]')!
  const q = <T extends Element>(selector: string) => panel.querySelector<T>(selector)!
  return {
    files, item, panel, q,
    open: async (one: Recording) => {
      item.open(one, root.querySelector('button')!)
      await flush()
    },
    buttons: () => [...panel.querySelectorAll('.smv-btn')].map((one) => one.textContent),
    way: (label: string) => [...panel.querySelectorAll<HTMLButtonElement>('.smv-btn')].find((one) => one.textContent === label)!,
  }
}

/** A film that plays: jsdom has none, so it is one in name. */
function playing(video: HTMLVideoElement, duration = 42) {
  const is = { paused: true, currentTime: 0, duration }
  for (const name of ['paused', 'currentTime', 'duration'] as const) {
    Object.defineProperty(video, name, { configurable: true, get: () => is[name], set: (value) => { (is as Record<string, unknown>)[name] = value } })
  }
  const now = (paused: boolean, event: string) => {
    is.paused = paused
    video.dispatchEvent(new Event(event))
  }
  video.play = vi.fn(async () => now(false, 'play'))
  video.pause = vi.fn(() => now(true, 'pause'))
  return is
}

beforeEach(() => {
  let made = 0
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => `blob:${++made}`), revokeObjectURL: vi.fn() }))
})
afterEach(() => {
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('a look at a film', () => {
  it('shows how it begins until it is read, says what it is, and saves each of its files', async () => {
    const { files, item, open, panel, q, buttons, way } = made()
    await open(film({ by: 'Claude', files: [COPY, FILE], notes: ['kept <as> recorded'] }))
    expect(panel.querySelector('h2')!.textContent).toBe('Share a list')
    expect(q('.smv-dialog-box > p').textContent).toMatch(/^Today, \d\d:\d\d, recorded by Claude$/)
    const video = q<HTMLVideoElement>('video')
    // The whole one is looked at, not its small copy.
    expect(vi.mocked(files.file).mock.calls).toEqual([['f1.small.jpg'], ['f1.mp4']])
    expect([video.poster, video.src, q('.smv-look').hasAttribute('data-reading')]).toEqual(['blob:1', 'blob:2', false])
    expect(q('.smv-look-note').textContent).toBe('kept <as> recorded')
    expect([...panel.querySelectorAll('.smv-files p')].map((one) => one.textContent))
      .toEqual(['MP4 for a pull request450 × 976, 2.5 MB', 'MP4900 × 1952, 4.3 MB'])
    expect(buttons()).toEqual(['Save', 'Save', 'Delete', 'Done'])
    q<HTMLElement>('.smv-look').click()
    q<HTMLElement>('[data-smv-save="1"]').click()
    expect(files.save).toHaveBeenCalledExactlyOnceWith(FILE)
    way('Done').click()
    expect([panel.hidden, vi.mocked(URL.revokeObjectURL).mock.calls]).toEqual([true, [['blob:1'], ['blob:2']]])
    item.destroy()
    expect(document.querySelector('[role="dialog"]')).toBeNull()
  })

  it('plays, pauses and goes to where it is wanted', async () => {
    const { open, q } = made()
    await open(film({ small: null }))
    const video = q<HTMLVideoElement>('video')
    const is = playing(video)
    const button = q<HTMLButtonElement>('[data-smv-play]')
    const seek = q<HTMLInputElement>('[data-smv-seek]')
    const played = () => q('[data-smv-played]').textContent
    expect([button.title, played()]).toEqual(['Play', '0:00 of 0:42'])
    button.click()
    await flush()
    is.currentTime = 21
    video.dispatchEvent(new Event('timeupdate'))
    expect([button.title, seek.value, seek.style.getPropertyValue('--at'), played()]).toEqual(['Pause', '500', '50.0%', '0:21 of 0:42'])
    button.click()
    expect(button.getAttribute('aria-label')).toBe('Play')
    seek.value = '250'
    seek.dispatchEvent(new Event('input'))
    expect([is.currentTime, played()]).toEqual([10.5, '0:10 of 0:42'])
    // How long it is comes from the list while the film does not say.
    is.duration = Number.NaN
    video.dispatchEvent(new Event('loadedmetadata'))
    expect(played()).toBe('0:10 of 0:42')
    video.play = vi.fn(async () => { throw new Error('not allowed') })
    button.click()
    await flush()
    expect(button.title).toBe('Play')
  })

  it('has a small copy made for a pull request, once, and shows it with its files', async () => {
    let done: (one: Recording | null) => void = () => undefined
    const small = vi.fn(() => new Promise<Recording | null>((answer) => { done = answer }))
    const { item, open, buttons, way, panel } = made({ small })
    await open(film())
    way('Make a small one for a pull request').click()
    expect([way('Making a small one').disabled, small.mock.calls.length]).toEqual([true, 1])
    done(film({ files: [FILE, COPY] }))
    await flush()
    expect(buttons()).toEqual(['Save', 'Save', 'Delete', 'Done'])
    // It could not be made: it is offered again. Looked away meanwhile, nothing is drawn.
    await open(film())
    way('Make a small one for a pull request').click()
    done(null)
    await flush()
    expect(buttons()).toContain('Make a small one for a pull request')
    way('Make a small one for a pull request').click()
    item.close()
    done(film({ files: [FILE, COPY] }))
    await flush()
    expect(panel.hidden).toBe(true)
  })

  it('says that its file is not on the disk any more, or could not be read', async () => {
    const file = vi.fn().mockRejectedValueOnce(new Error('no small one')).mockRejectedValueOnce(new TransportError('there is no recording', 404)).mockRejectedValueOnce(new Error('busy'))
    const { open, q } = made({ file })
    await open(film())
    expect(q('.smv-look').textContent).toBe('It is not on the disk any more.')
    await open(film({ small: null }))
    expect(q('.smv-look').textContent).toBe('It could not be read.')
  })

  it('shows a GIF as it is, and one whose files are all gone by its words', async () => {
    const { open, panel, q, buttons } = made({}, [])
    await open(film({ files: [GIF] }))
    expect([q<HTMLImageElement>('.smv-look img').alt, panel.querySelector('.smv-film')]).toEqual(['Share a list', null])
    // A server that offers nothing more has a file to save, and that is all.
    expect(buttons()).toEqual(['Save', 'Done'])
    await open(film({ files: [], small: null }))
    expect(panel.querySelector('.smv-look')).toBeNull()
  })
})

describe('a look at a picture', () => {
  it('shows it, copies it and deletes it', async () => {
    const { files, open, panel, buttons, way, q } = made()
    await open(picture({ by: 'Claude' }))
    expect(q('.smv-dialog-box > p').textContent).toContain('taken by Claude')
    expect([q<HTMLImageElement>('.smv-look img').src, buttons()]).toEqual(['blob:1', ['Save', 'Delete', 'Copy']])
    way('Copy').click()
    expect([panel.hidden, vi.mocked(files.copyPicture).mock.calls.length]).toEqual([true, 1])
    await open(picture())
    way('Delete').click()
    expect([panel.hidden, vi.mocked(files.delete).mock.calls.length]).toEqual([true, 1])
  })

  it('that was closed before it was read is let go', async () => {
    let read: (blob: Blob) => void = () => undefined
    const { open, item } = made({ file: vi.fn(() => new Promise<Blob>((done) => { read = done })) })
    await open(picture())
    await open(picture({ id: 'p2', title: 'Another' }))
    const late = read
    item.close()
    await open(picture({ id: 'p3', title: 'A third' }))
    late(new Blob(['late']))
    await flush()
    expect(URL.createObjectURL).not.toHaveBeenCalled()
  })

  it('that failed to be read once another is looked at says nothing of it', async () => {
    let fail: (error: Error) => void = () => undefined
    const file = vi.fn().mockImplementationOnce(() => new Promise<Blob>((_done, failed) => { fail = failed })).mockResolvedValue(new Blob())
    const { open, q } = made({ file })
    await open(picture())
    await open(picture({ id: 'p2' }))
    fail(new Error('late'))
    await flush()
    expect(q('.smv-look img')).not.toBeNull()
  })
})
