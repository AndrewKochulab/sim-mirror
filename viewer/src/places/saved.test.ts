// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { film, FILE, picture } from '../../test-support/kept'
import { CLOCK, flush } from '../../test-support/viewer-harness'
import { lucideSvg } from '../icons'
import { createLayers } from '../popover'
import type { Recording, RecordingList } from '../protocol.generated'
import type { KeptFiles } from './kept-files'
import { savedPlace, type SavedOptions } from './saved'

const listOf = (recordings: Recording[], more: object = {}): RecordingList =>
  ({ recordings, recording: null, finishing: [], offers: ['delete', 'copy', 'show'], ...more }) as RecordingList
const ALL = listOf([film(), picture(), film({ id: 'f2', title: 'An <old> one', small: null, by: 'Claude' })])

async function made(list = vi.fn(async () => ALL), more: Partial<SavedOptions> = {}) {
  const root = document.createElement('div')
  const into = root.appendChild(document.createElement('div'))
  document.body.append(root)
  const files = {
    file: vi.fn(async (name: string) => new Blob([name])), save: vi.fn(async () => undefined), copyPicture: vi.fn(async () => undefined),
    show: vi.fn(async () => undefined), delete: vi.fn(async () => undefined), small: vi.fn(async () => null),
  } satisfies KeptFiles
  const item = { open: vi.fn(), close: vi.fn(), destroy: vi.fn() }
  const onOffers = vi.fn()
  const drawn = savedPlace({ root, icon: lucideSvg, layers: createLayers(), list, files, item, onOffers, now: () => Date.parse('2026-06-10T12:00:00Z'), ...more }).draw(into)
  const first = into.querySelector('.smv-kept-list')!.innerHTML
  await flush()
  const menu = root.querySelector<HTMLElement>('[role="menu"]')!
  return {
    root, into, list, files, item, onOffers, drawn, first, menu,
    titles: () => [...into.querySelectorAll('.smv-kept strong')].map((one) => one.textContent),
    show: (id: string) => into.querySelector<HTMLElement>(`[data-smv-show="${id}"]`)!.click(),
    look: (id: string) => into.querySelector<HTMLElement>(`[data-smv-look="${id}"]`)!,
    dots: (id: string) => into.querySelector<HTMLElement>(`[data-smv-more="${id}"]`)!,
    rows: () => [...menu.querySelectorAll<HTMLElement>('[role="menuitem"]')],
  }
}

beforeEach(() => {
  vi.useFakeTimers(CLOCK)
  let count = 0
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => `blob:${++count}`), revokeObjectURL: vi.fn() }))
})
afterEach(() => {
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('what is kept', () => {
  it('is listed as the server has it, films and pictures together, each with a small picture', async () => {
    const { first, into, titles, look, onOffers, drawn } = await made()
    // Three rows stand there until it is read.
    expect(first.match(/<li/g)).toHaveLength(3)
    expect(titles()).toEqual(['Share a list', 'Weekend', 'An <old> one'])
    expect([look('f1').textContent, look('p1').textContent]).toEqual(['0:42', ''])
    expect(look('f1').querySelector('img')!.src).toMatch(/^blob:/)
    expect(look('f2').querySelector('img')).toBeNull()
    expect(into.querySelectorAll('.smv-kept p span')[2].textContent).toMatch(/, by Claude$/)
    expect(onOffers).toHaveBeenLastCalledWith(['delete', 'copy', 'show'])
    drawn.destroy()
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(2)
    expect(document.querySelector('[role="menu"]')).toBeNull()
  })

  it('is shown as recordings, or as pictures, and says when there are none', async () => {
    const { into, titles, show, drawn } = await made(vi.fn(async () => ALL))
    show('picture')
    expect([titles(), into.querySelector('[data-smv-show="picture"]')!.getAttribute('aria-pressed')]).toEqual([['Weekend'], 'true'])
    show('film')
    expect(titles()).toEqual(['Share a list', 'An <old> one'])
    drawn.destroy()
    const empty = await made(vi.fn(async () => listOf([])))
    for (const [id, words] of [['all', 'Nothing is kept yet'], ['film', 'No recordings yet'], ['picture', 'No pictures yet']]) {
      empty.show(id)
      expect(empty.into.querySelector('.smv-none')!.textContent).toBe(`${words}Record the screen, or take a picture.`)
    }
  })

  it('is read again every few seconds, sooner while a film is made, and is drawn again only when it changed', async () => {
    const list = vi.fn(async () => ALL)
    const { into, titles, look, dots, drawn } = await made(list)
    const row = into.querySelector('li')
    dots('p1').focus()
    await vi.advanceTimersByTimeAsync(10_000)
    expect([list.mock.calls.length, into.querySelector('li') === row]).toEqual([2, true])
    list.mockResolvedValue(listOf([picture({ title: 'Renamed' })]))
    look('p1').focus()
    await vi.advanceTimersByTimeAsync(10_000)
    expect(document.activeElement).toBe(look('p1'))
    dots('p1').focus()
    // Another page deleted the film: who stands on the picture stays there.
    list.mockResolvedValue(listOf([picture()], { finishing: [{ id: 'f3' }] }))
    await vi.advanceTimersByTimeAsync(10_000)
    expect([titles(), document.activeElement, into.querySelector('.smv-making')!.textContent])
      .toEqual([['Weekend'], dots('p1'), 'Making the film. It stands here in a moment.'])
    await vi.advanceTimersByTimeAsync(2000)
    expect(list).toHaveBeenCalledTimes(5)
    list.mockResolvedValue(listOf([], { finishing: [{ id: 'f3' }] }))
    const thumb = into.querySelector<HTMLElement>('[data-smv-look]')!
    thumb.focus()
    drawn.refresh!()
    await flush()
    expect([into.querySelector('.smv-none'), into.querySelector('.smv-making') === null]).toEqual([null, false])
    drawn.destroy()
    await vi.advanceTimersByTimeAsync(60_000)
    expect(list).toHaveBeenCalledTimes(6)
  })

  it('says when it could not be read, and tries again when asked', async () => {
    const list = vi.fn().mockRejectedValueOnce(new Error('busy')).mockResolvedValue({ recordings: [film()], recording: null } as unknown as RecordingList)
    const { into, titles, onOffers } = await made(list)
    expect(into.querySelector('.smv-none')!.textContent).toContain('The list could not be read')
    into.querySelector<HTMLElement>('[data-smv-again]')!.click()
    await flush()
    // An older server says neither what it is making nor what it can do.
    expect([titles(), onOffers.mock.lastCall]).toEqual([['Share a list'], [[]]])
    list.mockRejectedValue(new Error('busy'))
    await vi.advanceTimersByTimeAsync(10_000)
    expect(titles()).toEqual(['Share a list'])
  })

  it('stays as it is when an answer comes late, or after it was closed', async () => {
    const answers: Array<[(list: RecordingList) => void, (error: Error) => void]> = []
    const list = vi.fn(() => new Promise<RecordingList>((done, failed) => { answers.push([done, failed]) }))
    const { drawn, titles, files } = await made(list)
    drawn.refresh!()
    drawn.refresh!()
    answers[2][0](listOf([picture()]))
    await flush()
    answers[0][0](ALL)
    answers[1][1](new Error('late'))
    await flush()
    expect(titles()).toEqual(['Weekend'])
    let read: (blob: Blob) => void = () => undefined
    files.file.mockImplementation(() => new Promise((done) => { read = done }))
    drawn.refresh!()
    answers[3][0](ALL)
    await flush()
    drawn.destroy()
    vi.mocked(URL.createObjectURL).mockClear()
    read(new Blob())
    await flush()
    expect(URL.createObjectURL).not.toHaveBeenCalled()
  })

  it('reads a small picture once it comes into view, and leaves its place when it cannot be read', async () => {
    let seen: (entries: object[]) => void = () => undefined
    const observe = vi.fn()
    vi.stubGlobal('IntersectionObserver', class {
      constructor(then: typeof seen) { seen = then }
      observe = observe
      disconnect = vi.fn()
    })
    const { files, look, drawn } = await made()
    files.file.mockRejectedValueOnce(new Error('gone'))
    expect([observe.mock.calls.length, files.file.mock.calls.length]).toEqual([3, 0])
    seen([{ isIntersecting: false, target: look('p1') }, { isIntersecting: true, target: look('f1') }])
    await flush()
    expect([files.file.mock.calls, look('f1').querySelector('img')]).toEqual([[['f1.small.jpg']], null])
    drawn.destroy()
  })
})

describe('one that is kept', () => {
  it('is looked at with a press on its picture', async () => {
    const { item, look, into } = await made()
    into.click()
    look('p1').click()
    expect(item.open).toHaveBeenCalledExactlyOnceWith(ALL.recordings[1], look('p1'))
  })

  it('has behind its dots what can be done with it', async () => {
    const { files, dots, menu, rows } = await made()
    const press = (id: string, label: string) => {
      dots(id).click()
      rows().find((one) => one.querySelector('strong')!.textContent === label)!.click()
      expect(menu.hidden).toBe(true)
    }
    dots('f1').click()
    expect(rows().map((one) => one.querySelector('strong')!.textContent)).toEqual(['Save the MP4', 'Show it in Finder', 'Delete it'])
    expect([menu.getAttribute('aria-label'), document.activeElement, dots('f1').getAttribute('aria-expanded')]).toEqual(['Share a list', rows()[0], 'true'])
    menu.click()
    expect(menu.hidden).toBe(false)
    dots('f1').click()
    press('f1', 'Save the MP4')
    press('f1', 'Show it in Finder')
    press('f1', 'Delete it')
    press('p1', 'Copy')
    expect(files.save).toHaveBeenCalledExactlyOnceWith(FILE)
    expect([files.show, files.delete].map((call) => call.mock.calls.length)).toEqual([1, 1])
    expect(files.copyPicture).toHaveBeenCalledExactlyOnceWith(ALL.recordings[1])
  })

  it('offers only what the server can do with it', async () => {
    const { dots, rows } = await made(vi.fn(async () => listOf([picture()], { offers: [] })))
    dots('p1').click()
    expect(rows().map((one) => one.querySelector('strong')!.textContent)).toEqual(['Save the PNG', 'Copy'])
  })
})
