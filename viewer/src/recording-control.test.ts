// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { FakeSocket } from '../test-support/fake-socket'
import { settingsView } from '../test-support/settings'
import { CLOCK, DEVICE, flush, FULL, HELLO, live, noted, NOTE, socket } from '../test-support/viewer-harness'
import { lucideSvg } from './icons'
import { createNote } from './note'
import { createLayers } from './popover'
import type { Recording, RecordingFinishing, RecordingList, RecordingState } from './protocol.generated'
import type { Offers } from './reasons'
import { createRecordingControl, stillRendering, type RecordingControlOptions } from './recording-control'
import { createToast } from './toast'
import type { StoppedRecording } from './transport'

const UNDER_WAY: RecordingState = { id: 'r1', since_ms: 0, by: 'person', max_ms: 300_000, part: null }
const KEPT: Recording = {
  id: 'r1', kind: 'film', title: null, by: 'person', small: 'r1.small.jpg', device: 'Test iPhone',
  started_at: '2026-09-29T00:45:15Z', duration_ms: 600_000, notes: [], capture: null,
  files: [{ name: 'r1.mp4', path: '/r/r1.mp4', format: 'mp4', bytes: 9_000_000, width: 900, height: 1952 }],
}
/** What a stop answers of a recording that takes longer to render than the server waits. */
const RENDERING: StoppedRecording = {
  ...KEPT, files: [], rendering: true, notes: ['still being rendered; it will be kept at /r/r1.mp4, and listed with the recordings once it is'],
}
const COPIED: Recording = {
  ...KEPT, files: [...KEPT.files, { name: 'r1.pr.mp4', path: '/r/r1.pr.mp4', format: 'mp4', bytes: 2_500_000, width: 450, height: 976 }],
}
const FINISHING: RecordingFinishing = {
  id: 'r1', device: 'Test iPhone', started_at: '2026-09-29T00:45:15Z', recorded_ms: 600_000, stopped_by_itself: false, paths: ['/r/r1.mp4'],
}
const OTHER: Recording = { ...KEPT, id: 'r0' }
const HERE: Offers = {
  mac: true, takesText: false, settings: true, pick: false, beside: false, terminal: false,
} as unknown as Offers

function listed(recordings: Recording[], finishing: RecordingFinishing[] | null = []): RecordingList {
  // An older server sends no `finishing`.
  return { recordings, recording: null, ...(finishing ? { finishing } : {}) } as RecordingList
}

/** A control on its own: its transport's calls to read, its button and what it says. */
function control(transport: object = {}, more: Partial<RecordingControlOptions> = {}) {
  const calls = {
    startRecording: vi.fn(async () => UNDER_WAY),
    stopRecording: vi.fn(async (): Promise<StoppedRecording> => KEPT),
    recordings: vi.fn(async () => listed([], [FINISHING])),
    ...transport,
  }
  const root = document.createElement('div')
  document.body.append(root)
  const [button, toggle] = [0, 1].map(() => root.appendChild(document.createElement('button')))
  const [panel, noteEl, clock] = [0, 1, 2].map(() => root.appendChild(document.createElement('div')))
  const saved = { look: vi.fn(), changed: vi.fn() }
  const onPick = vi.fn()
  const onPart = vi.fn()
  const made = createRecordingControl({
    button, clock, root, sizeToggle: toggle, sizePanel: panel, layers: createLayers(), icon: lucideSvg,
    note: createNote(noteEl, NOTE), toast: createToast(root, lucideSvg), saved, transport: calls, device: () => DEVICE, can: () => HERE,
    onPick, onPart, ...more,
  })
  made.offer(true, true)
  const toast = root.querySelector<HTMLElement>('.smv-toast')!
  const press = async (one: HTMLElement) => {
    one.click()
    await flush()
  }
  return {
    calls, root, button, toggle, panel, noteEl, clock, saved, onPick, onPart, made, toast, press,
    /** What stands over the device: what the note says, or else the toast. */
    says: () => (noteEl.hidden ? toast.textContent! : noteEl.textContent!.trim()),
    row: (id: string) => panel.querySelector<HTMLButtonElement>(id === 'part' ? '[data-smv-part]' : `[data-smv-size="${id}"]`)!,
    async recordAndStop() {
      await press(button)
      await press(button)
    },
  }
}

/** Let `ms` go by on the fake clock, a second at a time, each look answered before the next second. */
async function pass(ms: number) {
  for (let left = ms; left > 0; left -= 1000) {
    await vi.advanceTimersByTimeAsync(Math.min(left, 1000))
    await flush()
  }
}

beforeEach(() => {
  FakeSocket.reset()
  vi.stubGlobal('WebSocket', FakeSocket)
  vi.stubGlobal('createImageBitmap', vi.fn(async () => ({ width: 1206, height: 2622, close: vi.fn() })))
  HTMLCanvasElement.prototype.getContext = vi.fn(() => ({ drawImage: vi.fn() })) as never
  vi.useFakeTimers(CLOCK)
})

afterEach(() => {
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('Record', () => {
  const calls = () => ({
    startRecording: vi.fn(async (): Promise<RecordingState> => UNDER_WAY), stopRecording: vi.fn(async (): Promise<StoppedRecording> => KEPT),
    recordingFile: vi.fn(async () => new Blob(['movie'])),
  })

  it('is offered only where the device can be recorded and the transport can ask', async () => {
    const without = await live()
    expect(without.$<HTMLButtonElement>('[data-smv="record"]').hidden).toBe(true)
    document.body.innerHTML = ''
    const viewOnly = await live({ transport: calls() }, { ...HELLO, capabilities: FULL.filter((capability) => capability !== 'record') })
    expect(viewOnly.$<HTMLButtonElement>('[data-smv="record"]').hidden).toBe(true)
    expect(viewOnly.$<HTMLButtonElement>('[data-smv="record-size"]').hidden).toBe(true)
  })

  it('starts, counts and stops, and says that the film is there', async () => {
    const { button, clock, press, says, saved, toast, calls: { startRecording } } = control()
    expect([button.title, clock.hidden]).toEqual(['Record: as the settings say', true])
    await press(button)
    expect(startRecording).toHaveBeenCalledExactlyOnceWith(undefined, {})
    expect([button.getAttribute('aria-pressed'), button.title, clock.textContent]).toEqual(['true', 'Stop recording', '0:00'])
    await pass(72_000)
    expect(clock.textContent).toBe('1:12')
    await press(button)
    expect([says(), clock.hidden, button.getAttribute('aria-pressed')]).toEqual(['Recorded 10:00Look at it', true, 'false'])
    // The film itself is at hand: a list that cannot be read keeps nobody from it.
    toast.querySelector('button')!.click()
    expect(saved.look).toHaveBeenCalledExactlyOnceWith(KEPT, button)
    expect(saved.changed).toHaveBeenCalled()
  })

  it('shows one an agent began, by whom, and lets a person stop it', async () => {
    const { button, clock, made, press, says } = control({ stopRecording: vi.fn(async () => { throw new Error('nothing is being recorded') }) })
    const by = 'Claude · <notes>'
    made.applyDevice({ ...DEVICE, recording: { ...UNDER_WAY, by } })
    made.applyDevice({ ...DEVICE, recording: { ...UNDER_WAY, by } })
    expect([button.title, clock.textContent]).toEqual([`Stop recording, which ${by} started`, `0:00${by}`])
    await press(button)
    expect(says()).toBe('nothing is being recorded')
    made.applyDevice({ ...DEVICE, recording: null })
    expect(button.getAttribute('aria-pressed')).toBe('false')
  })

  it('says why it could not begin', async () => {
    const { button, press, says } = control({
      startRecording: vi.fn().mockRejectedValueOnce(new Error('')).mockRejectedValueOnce(new Error('Another one is under way.')),
    })
    await press(button)
    expect(says()).toBe('The recording could not be made.')
    await press(button)
    expect(says()).toBe('Another one is under way.')
  })

  it('lets go of its clock when the viewer goes', async () => {
    const { $, view } = await live({ transport: calls() })
    $<HTMLButtonElement>('[data-smv="record"]').click()
    await flush()
    view.setActive(false)
    await flush()
    view.destroy()
    expect(vi.getTimerCount()).toBe(0)
  })
})

describe('how the next one is recorded', () => {
  it('is chosen beside Record, holds, and is asked for', async () => {
    const { calls: { startRecording, stopRecording }, root, button, toggle, panel, press, row, says } = control()
    toggle.click()
    expect([panel.hidden, toggle.getAttribute('aria-expanded')]).toEqual([false, 'true'])
    expect([...panel.querySelectorAll('[role^="menuitem"]')].map((item) => item.textContent)).toEqual([
      'As the settings sayMP4, the size of the screen', 'For a pull requestMP4, 450 wide', 'BothThe whole one, and a small copy',
      'As a GIF600 wide, 12 pictures a second', 'Only a part of the screenPress what should be in it',
    ])
    expect([row('full').getAttribute('aria-checked'), document.activeElement]).toEqual(['true', row('full')])
    toggle.click()
    expect(panel.hidden).toBe(true)
    toggle.click()
    panel.click()
    expect(panel.hidden).toBe(false)
    for (const [size, mark, title, asked] of [
      ['both', '+PR', 'both', [undefined, { also: 'pr' }]], ['pr', 'PR', 'for a pull request', [undefined, { preset: 'pr' }]],
      ['gif', 'GIF', 'as a gif', ['gif', {}]], ['full', '', 'as the settings say', [undefined, {}]],
    ] as const) {
      if (panel.hidden) toggle.click()
      row(size).click()
      expect([panel.hidden, toggle.textContent, toggle.title, document.activeElement]).toEqual([true, mark, `How it is recorded: ${title}`, toggle])
      expect(button.title).toBe(`Record: ${title}`)
      stopRecording.mockResolvedValueOnce(COPIED)
      await press(button)
      expect(startRecording).toHaveBeenLastCalledWith(...asked)
      // It is the next recording's.
      expect(toggle.disabled).toBe(true)
      await press(button)
      expect([toggle.disabled, says()]).toEqual([false, 'Recorded 10:00Look at it'])
    }
    expect(root.contains(document.activeElement)).toBe(true)
  })

  it('says what a GIF is as the settings have it, once they were read', async () => {
    let answer: (is: { width: number; fps: number } | null) => void = () => undefined
    const gif = vi.fn(() => new Promise<{ width: number; fps: number } | null>((done) => { answer = done }))
    const { toggle, row } = control({}, { gif })
    const is = () => row('gif').querySelector('span:last-child')!.textContent
    toggle.click()
    expect(is()).toContain('600 wide')
    answer({ width: 480, fps: 10 })
    await flush()
    expect([is(), document.activeElement]).toEqual(['480 wide, 10 pictures a second', row('full')])
    toggle.click()
    toggle.click()
    answer(null)
    await flush()
    toggle.click()
    toggle.click()
    toggle.click()
    answer({ width: 300, fps: 5 })
    await flush()
    // Closed by then, nothing is drawn; and what could not be read stays as it was.
    gif.mockRejectedValueOnce(new Error('gone'))
    toggle.click()
    await flush()
    expect(is()).toBe('480 wide, 10 pictures a second')
  })

  it('reads the settings of a transport that has them', async () => {
    const values = (width: unknown) => ({ ...settingsView(), settings: [{ path: 'recording.gif_width', value: width }, { path: 'recording.gif_fps', value: 8 }] })
    const settings = vi.fn().mockResolvedValueOnce(values(320)).mockResolvedValue(values(null))
    const { $ } = await live({ transport: { startRecording: vi.fn(), stopRecording: vi.fn(), recordingFile: vi.fn(), settings, changeSettings: vi.fn() } })
    const toggle = $<HTMLButtonElement>('[data-smv="record-size"]')
    for (let time = 0; time < 3; time++) {
      toggle.click()
      await flush()
    }
    expect($('[data-smv-size="gif"]').textContent).toBe('As a GIF320 wide, 8 pictures a second')
  })

  it('says when a server kept no copy, and only when this viewer asked for one', async () => {
    const { calls: { stopRecording }, button, toggle, press, row, says, recordAndStop, made } = control()
    toggle.click()
    row('both').click()
    // A server older than the copy ignores the ask and says nothing of it.
    await recordAndStop()
    expect(says()).toBe('No copy for a pull request was kept: this server does not make one.')
    // One that could not make it says why itself, with the film.
    stopRecording.mockResolvedValueOnce({ ...KEPT, notes: ['no pr copy: the recording was kept as it was'] })
    await recordAndStop()
    expect(says()).toBe('Recorded 10:00Look at it')
    // One an agent started was not asked for a copy here.
    made.applyDevice({ ...DEVICE, recording: { ...UNDER_WAY, by: 'Claude · notes' } })
    await press(button)
    expect(says()).toBe('Recorded 10:00Look at it')
  })

  it('closes its menu when a recording begins elsewhere, or the device cannot be recorded', () => {
    const { made, toggle, panel, root } = control()
    toggle.click()
    expect(panel.hidden).toBe(false)
    made.applyDevice({ ...DEVICE, recording: UNDER_WAY })
    expect([panel.hidden, toggle.disabled]).toEqual([true, true])
    made.applyDevice({ ...DEVICE, recording: null })
    toggle.click()
    root.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    expect([panel.hidden, document.activeElement]).toEqual([true, toggle])
    toggle.click()
    made.offer(false, false)
    expect([panel.hidden, toggle.hidden]).toEqual([true, true])
    made.applyDevice(null)
    made.destroy()
  })
})

describe('only a part of the screen', () => {
  it('is what is pressed next, and is marked while it is recorded', async () => {
    const part = { x: 0.1, y: 0.2, width: 0.3, height: 0.1 }
    const { calls: { startRecording }, noteEl, toggle, row, onPick, onPart } = control({ startRecording: vi.fn(async () => ({ ...UNDER_WAY, part })) })
    toggle.click()
    row('part').click()
    expect(noteEl.textContent).toContain('What should be in the film?')
    expect(startRecording).not.toHaveBeenCalled()
    onPick.mock.lastCall![0]([0.25, 0.75])
    await flush()
    expect(startRecording).toHaveBeenCalledExactlyOnceWith(undefined, { around: [0.25, 0.75] })
    expect(noteEl.hidden).toBe(true)
    expect(onPart).toHaveBeenLastCalledWith(part)
  })

  it('is not asked for once a person thinks again, records all of it, or the device goes', async () => {
    const { made, button, toggle, row, onPick, press } = control()
    const pick = () => {
      toggle.click()
      row('part').click()
      expect(onPick.mock.lastCall![0]).toBeTypeOf('function')
    }
    pick()
    made.whole()
    expect(onPick).toHaveBeenLastCalledWith(null)
    pick()
    made.offer(false, false)
    expect(onPick).toHaveBeenLastCalledWith(null)
    made.offer(true, true)
    pick()
    await press(button)
    expect(onPick).toHaveBeenLastCalledWith(null)
  })

  it('is not offered where nothing on the screen can be told apart', () => {
    const { made, toggle, row } = control()
    made.offer(true, false)
    toggle.click()
    expect(row('part')).toBeNull()
  })

  it('takes the press itself: the device does not get it, and its mark stands where the server says', async () => {
    const part = { x: 0.1, y: 0.2, width: 0.3, height: 0.1 }
    const startRecording = vi.fn(async (_format: unknown, _ask: unknown) => ({ ...UNDER_WAY, part }))
    const { $, canvas, view } = await live({ transport: { startRecording, stopRecording: vi.fn(), recordingFile: vi.fn() } })
    const mark = $<HTMLElement>('i[data-smv-part]')
    const down = (clientX: number, clientY: number, button = 0) => {
      const event = new MouseEvent('pointerdown', { bubbles: true, cancelable: true, clientX, clientY, button })
      Object.defineProperty(event, 'pointerId', { value: 1 })
      canvas.dispatchEvent(event)
    }
    const pick = () => {
      $<HTMLButtonElement>('[data-smv="record-size"]').click()
      $<HTMLButtonElement>('button[data-smv-part]').click()
      expect(canvas.hasAttribute('data-picking')).toBe(true)
    }
    pick()
    expect(noted(view)).toBe('What should be in the film? | Press one thing on the screen. Only this part is recorded. | Never mind')
    $<HTMLButtonElement>('[data-smv-note] .smv-btn').click()
    expect([canvas.hasAttribute('data-picking'), noted(view)]).toEqual([false, ''])
    pick()
    const heard = socket().sent.length
    down(900, 900)
    down(201, 437, 2)
    expect(startRecording).not.toHaveBeenCalled()
    down(201, 437)
    await flush()
    expect(startRecording).toHaveBeenCalledExactlyOnceWith(undefined, { around: [0.5, 0.5] })
    expect([socket().sent.length, canvas.hasAttribute('data-picking')]).toEqual([heard, false])
    expect([mark.hidden, mark.style.left, mark.style.top, mark.style.width, mark.style.height]).toEqual([false, '10%', '20%', '30%', '10%'])
    socket().message({ type: 'status', ...DEVICE, recording: null })
    await flush()
    expect(mark.hidden).toBe(true)
  })
})

describe('a film that is not as asked', () => {
  const words = (noteEl: HTMLElement) => [...noteEl.querySelectorAll('strong, p > span, .smv-btn')].map((one) => one.textContent)

  it('stopped by itself, at the longest one may take, however it is asked for', async () => {
    const long = { ...KEPT, stopped_by_itself: true }
    const { calls: { startRecording, stopRecording }, made, button, noteEl, press, saved } = control({ stopRecording: vi.fn(async () => long) })
    await press(button)
    // The device is no longer recorded, and nobody here stopped it.
    made.applyDevice({ ...DEVICE, recording: null })
    await flush()
    expect(stopRecording).toHaveBeenCalledOnce()
    expect(words(noteEl)).toEqual(['It stopped by itself after 5 minutes', 'The film is kept. You can allow longer ones.', 'Allow longer', 'Look at it'])
    made.look('r1')
    expect(saved.look).toHaveBeenLastCalledWith(long, button)
    made.look('r9')
    expect(saved.look).toHaveBeenLastCalledWith('r9', button)
    for (const [max, said] of [[90_000, '90 seconds'], [60_000, '1 minute']] as const) {
      startRecording.mockResolvedValueOnce({ ...UNDER_WAY, max_ms: max })
      await press(button)
      await press(button)
      expect(words(noteEl)[0]).toBe(`It stopped by itself after ${said}`)
    }
  })

  it('is not asked for again when somebody else stopped it', async () => {
    const { made, button, press, says, clock } = control({ stopRecording: vi.fn(async () => { throw new Error('nothing is being recorded') }) })
    await press(button)
    made.applyDevice({ ...DEVICE, recording: null })
    await flush()
    expect([says(), clock.hidden, button.getAttribute('aria-pressed')]).toEqual(['', true, 'false'])
  })

  it('stutters: the note says what the screen sent', async () => {
    const capture = { fps: 60, pictures: 100, busiest_fps: 3, longest_gap_ms: 900, stutters: true } as Recording['capture']
    const { noteEl, recordAndStop } = control({ stopRecording: vi.fn(async () => ({ ...KEPT, capture })) })
    await recordAndStop()
    expect(words(noteEl)).toEqual(['The film stutters', 'The screen sent 3 pictures a second. For a smooth film it takes 60.', 'Look at it'])
  })

  it('could not be made: what was recorded is kept, and the Finder shows it on the Mac it is on', async () => {
    const why = 'ffmpeg stopped; the raw recording is kept at /r/r-7.raw'
    const { button, noteEl, recordAndStop } = control({ stopRecording: vi.fn(async () => { throw new Error(why) }) })
    await recordAndStop()
    expect(words(noteEl)).toEqual(['The film could not be made', 'What was recorded is not lost. It is kept as it came.', 'Show it in Finder'])
    expect(noteEl.querySelector<HTMLElement>('.smv-btn')!.dataset.smvKept).toBe('r-7')
    expect([noteEl.querySelector<HTMLElement>('[title*="ffmpeg"]')?.title, button.getAttribute('aria-pressed')]).toEqual([why, 'false'])

    const elsewhere = control({ stopRecording: vi.fn(async () => { throw new Error(`the raw recording is kept there`) }) }, { can: () => ({ ...HERE, mac: false }) })
    await elsewhere.recordAndStop()
    expect(words(elsewhere.noteEl)).toHaveLength(2)

    const nothing = control({ stopRecording: vi.fn(async () => ({ ...KEPT, files: [] })) })
    await nothing.recordAndStop()
    expect(words(nothing.noteEl)[0]).toBe('The film could not be made')
  })
})

describe('a recording still being rendered when it stopped', () => {
  it('is told of once it is kept, looked for less often as it takes longer', async () => {
    const recordings = vi.fn<() => Promise<RecordingList>>()
      .mockRejectedValueOnce(new Error('the server is busy'))
      .mockResolvedValueOnce(listed([OTHER], null))
      .mockResolvedValueOnce(listed([OTHER], [FINISHING]))
      .mockResolvedValueOnce(listed([KEPT, OTHER], []))
    const { clock, says, recordAndStop } = control({ stopRecording: vi.fn(async () => RENDERING), recordings })
    await recordAndStop()
    expect([clock.hidden, clock.textContent, says()]).toEqual([false, 'Making the film', ''])
    // Every few seconds, each wait longer than the last: a failed look, and an older server's list, look again.
    for (const [wait, looks] of [[1999, 0], [1, 1], [2999, 1], [1, 2], [4500, 3]] as const) {
      await pass(wait)
      expect(recordings).toHaveBeenCalledTimes(looks)
    }
    expect(clock.textContent).toBe('Making the film')
    await pass(6750)
    expect(recordings).toHaveBeenCalledTimes(4)
    expect([clock.hidden, says()]).toEqual([true, 'Recorded 10:00Look at it'])
    await pass(60 * 60_000)
    expect(recordings).toHaveBeenCalledTimes(4)
  })

  it('says it could not be made when it is no longer being rendered and is not among those kept', async () => {
    const { calls, noteEl, recordAndStop } = control({ stopRecording: vi.fn(async () => RENDERING), recordings: vi.fn(async () => listed([OTHER])) })
    await recordAndStop()
    await pass(2000)
    expect(noteEl.textContent).toContain('The film could not be made')
    expect(noteEl.innerHTML).toContain('The recording of Test iPhone could not be kept')
    await pass(60_000)
    expect(calls.recordings).toHaveBeenCalledOnce()
  })

  it('is looked for at most half an hour: the film is in the list once it is made', async () => {
    const recordings = vi.fn(async () => listed([], [FINISHING]))
    const { clock, recordAndStop } = control({ stopRecording: vi.fn(async () => RENDERING), recordings })
    await recordAndStop()
    await pass(30 * 60_000)
    // 2, 3, 4.5 and 6.75 seconds apart, then every 10 seconds; the first look after half an hour is the last.
    expect(recordings).toHaveBeenCalledTimes(182)
    await pass(60 * 60_000)
    expect(recordings).toHaveBeenCalledTimes(183)
    expect([clock.hidden, vi.getTimerCount()]).toEqual([true, 0])
  })

  it('is no longer looked for once a new recording begins, here or elsewhere, or the control goes', async () => {
    let answer: (list: RecordingList) => void = () => undefined
    const pending = vi.fn(() => new Promise<RecordingList>((resolve) => { answer = resolve }))
    const slow = { stopRecording: vi.fn(async () => RENDERING) }
    const here = control({ ...slow, recordings: pending })
    await here.recordAndStop()
    await pass(2000)
    expect(pending).toHaveBeenCalledOnce()
    // A new recording, begun while a look is under way: what that look answers is not said.
    await here.press(here.button)
    answer(listed([KEPT]))
    await flush()
    expect(here.says()).toBe('')
    await pass(60_000)
    expect(pending).toHaveBeenCalledOnce()
    here.made.destroy()

    const elsewhere = control(slow)
    await elsewhere.recordAndStop()
    elsewhere.made.applyDevice({ ...DEVICE, recording: { ...UNDER_WAY, by: 'Claude' } })
    await pass(60_000)
    expect(elsewhere.calls.recordings).not.toHaveBeenCalled()
    elsewhere.made.destroy()

    const gone = control(slow)
    await gone.recordAndStop()
    gone.made.destroy()
    await pass(60_000)
    expect(gone.calls.recordings).not.toHaveBeenCalled()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('is known by its note when the transport does not pass `rendering` on', async () => {
    const { rendering: _, ...unsaid } = RENDERING
    const { calls, says, recordAndStop } = control({ stopRecording: vi.fn(async () => unsaid), recordings: vi.fn(async () => listed([KEPT])) })
    await recordAndStop()
    await pass(2000)
    expect(calls.recordings).toHaveBeenCalledOnce()
    expect(says()).toContain('Recorded 10:00')
  })

  it('is said to come by a transport that cannot list recordings', async () => {
    const { says, recordAndStop } = control({ stopRecording: vi.fn(async () => RENDERING), recordings: undefined })
    await recordAndStop()
    expect(says()).toBe('Making the film. It is kept in a moment')
    await pass(60_000)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('is told apart from one kept', () => {
    expect(stillRendering(RENDERING)).toBe(true)
    expect(stillRendering({ ...RENDERING, rendering: undefined })).toBe(true)
    expect(stillRendering(KEPT)).toBe(false)
    expect(stillRendering({ ...KEPT, files: [], notes: ['it could not be rendered: no helper'] })).toBe(false)
  })
})
