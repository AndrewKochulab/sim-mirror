// SPDX-License-Identifier: Apache-2.0
/**
 * The Record button: start recording the device's screen, see how long it has run, stop it, and be told what was kept.
 *
 * Whether the device is being recorded is the server's to say (the device's `recording`), so a recording an agent
 * started shows here too -- by whom -- and a person may stop it. A film that was kept is said in a few words with a way to
 * look at it (`toast.ts`, `saved.ts`); one that stopped by itself, stutters or could not be made is a note (`note.ts`).
 *
 * Beside the button, a menu (`popover.ts`) says how the next recording is kept: at full size as the settings say, as
 * the `pr` preset -- an MP4 small enough for a pull request -- both, or as a GIF. The choice holds while the viewer does.
 * It also records only a part of the screen: what is pressed on it next (`onPick`).
 *
 * A recording that takes longer to render than the server waits is said to be still rendering, with no files. The
 * viewer then looks for it among the recordings kept -- every few seconds, then less often, for up to half an hour --
 * and says so once it is there, or that it could not be made when it is no longer being rendered and is not.
 */
import { escapeHTML } from './escape'
import type { SavedFile } from './host'
import type { IconRenderer } from './icons'
import { elapsed, isPrCopy, PERSON } from './kept'
import { groupsMarkup, headMarkup } from './menu'
import type { Note } from './note'
import { createPopover, type Layers } from './popover'
import type { Device, Recording, RecordingPart, RecordingState } from './protocol.generated'
import { said, type About, type Offers } from './reasons'
import type { Saved } from './saved'
import type { Toast } from './toast'
import type { RecordingAsk, RecordingFormat, SimMirrorTransport, StoppedRecording } from './transport'

const TICK_MS = 1000
/** How long the viewer waits before it first looks for a recording still being rendered, and at most between looks. */
const LOOK_FIRST_MS = 2000
const LOOK_LONGEST_MS = 10_000
/** How long it looks before it stops: the film is in the list once it is made. */
const LOOK_FOR_MS = 30 * 60_000
/** How the server's note of a recording still being rendered begins, for a transport that does not pass `rendering`. */
const STILL_RENDERING = 'still being rendered'
/** What a refusal says where what was recorded was kept as it came. */
const RAW_KEPT = 'the raw recording is kept'

/** The recording calls the control needs, and `recordings`, to be told when one still being rendered is kept. */
export type RecordingTransport = Required<Pick<SimMirrorTransport, 'startRecording' | 'stopRecording'>>
  & Pick<SimMirrorTransport, 'recordings'>

/** How Record keeps the next recording. */
export type RecordingSize = 'full' | 'pr' | 'both' | 'gif'

interface Size {
  label: string
  /** What it keeps, under its label in the menu. */
  detail: string
  /** What the menu's button shows beside its caret. */
  mark: string
  format?: RecordingFormat
  ask: RecordingAsk
}

function gifIs({ width, fps }: { width: number; fps: number }): string {
  return `${width} wide, ${fps} pictures a second`
}

/** The sizes the menu offers; a GIF's measures are those of settings nobody changed. */
export const SIZES: Record<RecordingSize, Size> = {
  full: { label: 'As the settings say', detail: 'MP4, the size of the screen', mark: '', ask: {} },
  pr: { label: 'For a pull request', detail: 'MP4, 450 wide', mark: 'PR', ask: { preset: 'pr' } },
  both: { label: 'Both', detail: 'The whole one, and a small copy', mark: '+PR', ask: { also: 'pr' } },
  gif: { label: 'As a GIF', detail: gifIs({ width: 600, fps: 12 }), mark: 'GIF', format: 'gif', ask: {} },
}

export interface RecordingControlOptions {
  button: HTMLButtonElement
  /** Where the time recorded is shown. */
  clock: HTMLElement
  /** The viewer's root, for the size menu's keys. */
  root: HTMLElement
  /** The button beside Record that opens the size menu, and the menu's panel. */
  sizeToggle: HTMLButtonElement
  sizePanel: HTMLElement
  layers: Layers
  note: Note
  toast: Toast
  saved: Pick<Saved, 'look' | 'changed'>
  transport: RecordingTransport
  icon: IconRenderer
  /** The device recorded, and what can be offered here, for what is said. */
  device(): About | null
  can(): Offers
  /** Take the next press on the screen for this, and not for the device; null when it is the device's again. */
  onPick(take: ((at: readonly [number, number]) => void) | null): void
  /** How large a GIF is and how many pictures a second it has, where the settings can be read. */
  gif?(): Promise<{ width: number; fps: number } | null>
  /** The part of the screen being recorded, to be marked on it. */
  onPart(part: RecordingPart | null): void
  /** Told of each film made here, once it is kept. */
  onSaved?(saved: SavedFile): void
  now?(): number
}

export interface RecordingControl {
  /** Whether the device can be recorded: the button and its menu are offered only then. With `parts`, only a part of
   * its screen can be. */
  offer(on: boolean, parts: boolean): void
  /** How the device stands, as the server says: whether it is being recorded, since when and by whom. */
  applyDevice(device: Device | null): void
  /** Record all of the screen after all. */
  whole(): void
  /** Look at one that was kept. */
  look(id: string): void
  destroy(): void
}

/** Whether what a stop answered is a recording still being rendered, its files not yet kept. An older server's answer
 * never is. */
export function stillRendering(recording: StoppedRecording): boolean {
  return recording.rendering === true
    || (recording.files.length === 0 && recording.notes.some((line) => line.startsWith(STILL_RENDERING)))
}

/** How long it ran, in words: `5 minutes`, `90 seconds`. */
function ranFor(ms: number): string {
  const [count, unit] = ms % 60_000 === 0 ? [ms / 60_000, 'minute'] : [Math.round(ms / 1000), 'second']
  return `${count} ${unit}${count === 1 ? '' : 's'}`
}

/** What the raw recording a refusal speaks of is called, for the Finder. */
const rawOf = (message: string): string | null => /([\w-]+)\.raw\b/.exec(message)?.[1] ?? null

export function createRecordingControl(options: RecordingControlOptions): RecordingControl {
  const { button, clock, note, toast, saved, transport, icon, sizeToggle, sizePanel } = options
  const now = options.now ?? (() => Date.now())
  /** The recording under way: when it began, on this page's clock, who began it, and for how long it may run. */
  let under: { began: number, by: string, max: number } | null = null
  let timer: number | null = null
  let busy = false
  let size: RecordingSize = 'full'
  let parts = false
  let gif = SIZES.gif.detail
  /** What this viewer asked of the recording it started; null for one started elsewhere. */
  let asked: RecordingAsk | null = null
  /** Looking for a recording still being rendered among those kept: the next look's timer; null when not looking. */
  let looking: { timer: number } | null = null
  /** What was kept last here, to look at without a list to find it in. */
  let last: Recording | null = null

  const menu = createPopover({ root: options.root, toggle: sizeToggle, panel: sizePanel, layers: options.layers })

  function paint(): void {
    const recording = under !== null
    const { label, mark } = SIZES[size]
    button.setAttribute('aria-pressed', String(recording))
    // One a person began is stopped without a word on who.
    const by = under && under.by !== PERSON ? under.by : ''
    button.title = recording ? `Stop recording${by && `, which ${by} started`}` : `Record: ${label.toLowerCase()}`
    button.setAttribute('aria-label', recording ? 'Stop recording' : 'Record')
    button.innerHTML = icon(recording ? 'square' : 'record')
    button.disabled = busy
    sizeToggle.title = `How it is recorded: ${label.toLowerCase()}`
    sizeToggle.innerHTML = (mark && `<b>${mark}</b>`) + icon('down')
    // The size is the next recording's: it is not changed while one is under way.
    sizeToggle.disabled = busy || recording
    if (sizeToggle.disabled) menu.close('api')
    clock.hidden = !recording && !looking
    clock.innerHTML = recording ? elapsed(now() - under!.began) + (by && `<em>${escapeHTML(by)}</em>`) : looking ? 'Making the film' : ''
  }

  function paintSizes(): void {
    sizePanel.innerHTML = headMarkup('The next recording') + groupsMarkup([
      (Object.keys(SIZES) as RecordingSize[]).map((id) =>
        ({ label: SIZES[id].label, detail: id === 'gif' ? gif : SIZES[id].detail, checked: id === size, data: { smvSize: id } })),
      parts ? [{ label: 'Only a part of the screen', detail: 'Press what should be in it', icon: 'scan', data: { smvPart: '' } }] : [],
    ], icon)
    menu.place()
  }

  function follow(state: RecordingState | null): void {
    // A new recording is what is spoken of from now on, not one still being rendered before it.
    if (state) stopLooking()
    under = state ? { began: now() - state.since_ms, by: state.by, max: state.max_ms } : null
    options.onPart(state?.part ?? null)
    if (timer !== null) window.clearInterval(timer)
    timer = state ? window.setInterval(paint, TICK_MS) : null
    paint()
    saved.changed()
  }

  /** Say what became of a recording that is kept. */
  function kept(recording: Recording, wanted: RecordingAsk | null, limit: number | null): void {
    last = recording
    saved.changed()
    if (!recording.files.length) return notMade(recording.notes[0] ?? '', recording.id)
    options.onSaved?.({ id: recording.id, kind: 'film', file: recording.files[0].name })
    if (limit !== null) note.say(said.limit(recording.id, ranFor(limit), options.can()))
    else if (recording.capture?.stutters) note.say(said.stutters(recording.id, recording.capture, options.device()))
    else toast.tell({ title: `Recorded ${elapsed(recording.duration_ms)}`, way: { label: 'Look at it', press: () => look(recording.id) } })
    // A server older than the pr copy keeps the recording as its settings say, and says nothing of a copy.
    const copied = recording.files.some((file) => isPrCopy(recording, file)) || recording.notes.some((line) => line.includes('pr copy'))
    if (wanted?.also && !copied) note.sayText('No copy for a pull request was kept: this server does not make one.')
  }

  const notMade = (why: string, id: string | null) => note.say(said.notMade(options.can().mac ? id : null, why))

  const look = (id: string) => saved.look(last?.id === id ? last : id, button)

  function stopLooking(): void {
    if (looking !== null) window.clearTimeout(looking.timer)
    looking = null
  }

  /** Look for a recording still being rendered among those kept, until it is kept, is no longer being rendered, or
   * the wait is over; a failed look is tried again. */
  function lookFor(recording: Recording, wanted: RecordingAsk | null, limit: number | null): void {
    const list = transport.recordings?.bind(transport)
    if (!list) {
      toast.tell({ title: 'Making the film. It is kept in a moment', icon: 'clock' })
      return
    }
    stopLooking()
    const until = now() + LOOK_FOR_MS
    const look = { timer: 0 }
    let wait = LOOK_FIRST_MS
    const once = async () => {
      const answer = await list().catch(() => null)
      if (looking !== look) return
      const done = answer?.recordings.find((one) => one.id === recording.id)
      // An older server lists none still being rendered, so says nothing of one that is no longer.
      const gone = !done && answer?.finishing !== undefined && !answer.finishing.some((one) => one.id === recording.id)
      looking = done || gone || now() >= until ? null : look
      if (done) kept(done, wanted, limit)
      else if (gone) notMade(`The recording of ${recording.device} could not be kept; SimMirror's log says why.`, null)
      if (looking) again()
      else paint()
    }
    const again = () => {
      look.timer = window.setTimeout(() => void once(), wait)
      wait = Math.min(wait * 1.5, LOOK_LONGEST_MS)
    }
    looking = look
    paint()
    again()
  }

  async function start(more: RecordingAsk = {}): Promise<void> {
    note.hide()
    toast.hide()
    const { format, ask } = SIZES[size]
    const wanted = { ...ask, ...more }
    follow(await transport.startRecording(format, wanted))
    asked = wanted
  }

  async function stop(): Promise<void> {
    const wanted = asked
    const max = under?.max ?? null
    asked = null
    let recording: StoppedRecording
    try {
      recording = await transport.stopRecording()
    } catch (error) {
      const { message } = error as Error
      if (!message?.includes(RAW_KEPT)) throw error
      follow(null)
      return notMade(message, rawOf(message))
    }
    follow(null)
    const limit = recording.stopped_by_itself ? max : null
    if (stillRendering(recording)) lookFor(recording, wanted, limit)
    else kept(recording, wanted, limit)
  }

  /** Do one thing at a time, and say when it could not be done. */
  async function doing(work: () => Promise<void>): Promise<void> {
    busy = true
    paint()
    try {
      await work()
    } catch (error) {
      note.sayText((error as Error).message || 'The recording could not be made.')
    } finally {
      busy = false
      paint()
    }
  }

  /** The recording this viewer started is over, and nobody here stopped it: one at its limit is still answered. */
  async function ended(): Promise<void> {
    try {
      await stop()
    } catch {
      // Somebody else stopped it.
      follow(null)
    }
  }

  function whole(): void {
    options.onPick(null)
  }

  function pick(): void {
    note.say(said.whatToFilm())
    options.onPick((around) => {
      note.hide()
      void doing(() => start({ around }))
    })
  }

  const onButton = () => {
    whole()
    void doing(() => (under ? stop() : start()))
  }
  const onToggle = () => {
    if (menu.isOpen) return menu.close('toggle')
    menu.open()
    paintSizes()
    menu.focusItem('checked')
    void options.gif?.().then((is) => {
      const next = is ? gifIs(is) : gif
      if (next === gif || !menu.isOpen) return
      gif = next
      paintSizes()
      menu.focusItem('checked')
    }, () => undefined)
  }
  const onSizes = (event: Event) => {
    const target = (event.target as HTMLElement).closest<HTMLElement>('[data-smv-size], [data-smv-part]')
    if (!target) return
    menu.close('chosen')
    if (target.dataset.smvPart !== undefined) return pick()
    size = target.dataset.smvSize as RecordingSize
    paint()
  }
  button.addEventListener('click', onButton)
  sizeToggle.addEventListener('click', onToggle)
  sizePanel.addEventListener('click', onSizes)
  paint()

  return {
    offer(on, some) {
      parts = some
      button.hidden = !on
      sizeToggle.hidden = !on
      if (on) return
      menu.close('api')
      whole()
    },
    applyDevice(device) {
      const state = device?.recording ?? null
      if ((state === null) === (under === null) && (!state || !under || state.by === under.by)) return
      if (!state && asked && !busy && device) return void ended()
      // One that began elsewhere is not the one this viewer asked for.
      asked = null
      follow(state)
    },
    whole,
    look,
    destroy() {
      if (timer !== null) window.clearInterval(timer)
      stopLooking()
      button.removeEventListener('click', onButton)
      sizeToggle.removeEventListener('click', onToggle)
      sizePanel.removeEventListener('click', onSizes)
      menu.destroy()
    },
  }
}
