// SPDX-License-Identifier: Apache-2.0
/**
 * What the viewer's buttons do: those at the top (`top.ts`), in the bar under the device (`bar.ts`) and in its foot
 * (`foot.ts`), and the menus they open. A button the device cannot press is not there once the server has said what the
 * device can do, nor one the transport has no call for.
 *
 * Each menu stands at the button that opened it, and is walked with the arrow keys; Escape closes it and gives focus back
 * to that button (`popover.ts`). The list of devices (`device-picker.ts`) opens one beside the others, or -- through a
 * transport that shows only the scope's own -- picks the scope's own (`open-devices.ts`). Everything done now and then is
 * behind the dots (`more-menu.ts`). Settings open in a panel of their own (`settings.ts`), offered only by a
 * transport that reads settings. The badge in the foot says what would let the device be touched, or touched quickly: a
 * real device's and an Android device's is Set up touch (`touch-setup.ts`), and a simulator's opens the settings where its
 * connector is chosen.
 */
import { createBar, pressable, BAR_BUTTONS, type BarState, type HandCalls } from './bar'
import { isReal } from './device-kind'
import { DEVICES, pickerMarkup } from './device-picker'
import { createDisplayMenu, type DisplayMenu } from './display-menu'
import { escapeHTML } from './escape'
import type { Foot } from './foot'
import type { HostAction, SavedFile } from './host'
import type { IconRenderer } from './icons'
import { loadPlaces, NOT_LOADED } from './load-places'
import { groupsMarkup, headMarkup } from './menu'
import { moreRows } from './more-menu'
import { createNote } from './note'
import { createOpenDevices } from './open-devices'
import type { PlaceMenu } from './place-menu'
import { createPopover, type Layers } from './popover'
import { createPutAway } from './put-away'
import { said, wordsOf, type Offers, type Reason } from './reasons'
import { createRecordingControl, type RecordingControl } from './recording-control'
import { createSaved } from './saved'
import { createSettings } from './settings'
import type { SettingsPanel } from './settings-panel'
import type { Stage } from './stage'
import { couldBeTouched, sectionOf, standingOf } from './standing'
import { createToast } from './toast'
import { createTop, type OpenDevice } from './top'
import { createTouchSetup, type TouchSetupControl } from './touch-setup'
import { TEXT_MAX_CHARS } from './protocol.generated'
import type {
  Capability, Device, DeviceChoice, PanelButton, RecordingPart, ScopeStatus, ServerHello, SettingValue, SettingsView,
} from './protocol.generated'
import type { StatusView } from './status-view'
import type { SimMirrorTransport } from './transport'
import type { ViewerInput } from './viewer-input'
import type { ViewerStream } from './viewer-stream'

export type Placement = 'dock' | 'window' | 'page'

/** How long a button says that it copied. */
const COPIED_MS = 2000

/** Whether the page stands on the Mac whose devices it shows, so its System Settings are the ones that count. */
const onThisMac = () => /mac/i.test(navigator.platform) && navigator.maxTouchPoints === 0
  && ['127.0.0.1', 'localhost', '[::1]'].includes(window.location.hostname)

const percent = (share: number) => `${(share * 100).toFixed(2)}%`

const PRESSED = new Set<string>(BAR_BUTTONS.map(([button]) => button))

export interface ControlsOptions {
  el: HTMLElement
  /** Where each menu is drawn. */
  menus: Record<'picker' | 'display' | 'where' | 'recordSize' | 'more', HTMLElement>
  /** The note over the screen. */
  note: HTMLElement
  /** Where the settings panel is drawn. */
  settingsPanel: HTMLElement
  transport: SimMirrorTransport
  stream: ViewerStream
  status: StatusView
  input: ViewerInput
  stage: Stage
  foot: Foot
  icon: IconRenderer
  layers: Layers
  placement(): Placement
  /** Whether the view has no room for all of its buttons. */
  narrow(): boolean
  onPlace?(next: 'dock' | 'window'): void
  pageHref?: string
  onClose?(): void
  /** This page can show the server's film. */
  decodes(): boolean
  /** The page is SimMirror's own, opened from a terminal. */
  terminal?: boolean
  /** Show the device again, after nobody looked. */
  onShow(): void
  /** The device this view shows instead of the scope's own, by UDID, as the view was made; null to follow its own. */
  device?: string | null
  /** Told when a person picks what this view shows: a device's UDID, or null to follow the scope's own again. */
  onDevice?(udid: string | null): void
  /** What the page around the view can do. */
  actions?: readonly HostAction[]
  /** Told of each film and picture made here, once it is kept. */
  onSaved?(saved: SavedFile): void
  /** Told the settings each time they are read or changed here. */
  onSettings(view: SettingsView): void
}

export interface Controls {
  /** Draw every button again: the view is somewhere else, or has more or less room. */
  paint(): void
  /** What a start answered of the scope: which device is its own. */
  applyStart(scope: ScopeStatus): void
  applyHello(hello: ServerHello | null): void
  /** How the device stands: what it is, whether it is dark, and whether it is being recorded. */
  applyDevice(device: Device | null): void
  /** Say something over the screen without taking it away: input that did not go. */
  tell(message: string): void
  /** The server gave a reason while the screen goes on: input the device did not take, what an agent or an app did. */
  hear(reason: Reason): void
  /** Whether an agent works on the device now. */
  agentActs(on: boolean): void
  /** What can be offered here. */
  can(): Offers
  /** The device this view is for, whether it is there or not. */
  readonly shown: OpenDevice
  /** Ask which devices there are. */
  devices(): Promise<readonly DeviceChoice[]>
  destroy(): void
}

export function createControls(options: ControlsOptions): Controls {
  const { el, menus, transport, stream, status, input, stage, foot, icon, layers } = options
  const q = <T extends Element>(selector: string) => el.querySelector<T>(selector)!
  const button = (action: string) => q<HTMLButtonElement>(`[data-smv="${action}"]`)
  const putAway = createPutAway()
  let standingShown = false
  const mode = q<HTMLButtonElement>('[data-smv-mode]')
  const note = createNote(options.note, {
    icon, putAway,
    // Put away, what would let the device be touched is still in the foot.
    onStanding: (shown) => {
      standingShown = shown
      paintMode()
    },
  })
  const bar = createBar(el, icon)
  // Bound, since a host's transport may be an object whose methods use `this`.
  const calls: HandCalls = { turn: transport.turn?.bind(transport), keepPicture: transport.keepPicture?.bind(transport) }
  let hello: ServerHello | null = null
  let dark = false
  let working = false

  const open = createOpenDevices({
    transport, stream, status, note, device: options.device, onDevice: options.onDevice, onChange: () => paint(),
  })
  const top = createTop({ el, icon, onTab: (pin) => void open.show(pin), onUntab: (pin) => open.close(pin) })

  const toast = createToast(el, icon)
  const { settings: readSettings, changeSettings } = transport
  const { startRecording, stopRecording, recordingFile, recordings, changeDevice, kept } = transport
  const part = q<HTMLElement>('[data-smv-part]')
  /** Mark what of the screen is recorded. */
  function mark(at: RecordingPart | null): void {
    part.hidden = at === null
    if (at) Object.assign(part.style, { left: percent(at.x), top: percent(at.y), width: percent(at.width), height: percent(at.height) })
  }
  const saved = recordingFile
    ? createSaved({
      root: el, row: q('[data-smv-row]'), toggle: button('beside'), icon, layers, toast, calls: kept,
      recordings: recordings?.bind(transport), file: recordingFile.bind(transport), tell: (message) => note.sayText(message),
      onChange: () => stage.fit(), actions: options.actions,
    })
    : null
  const recording: RecordingControl | null = startRecording && stopRecording && saved
    ? createRecordingControl({
      button: button('record'), clock: q('[data-smv-rec]'), note, toast, saved, icon, root: el, layers,
      sizeToggle: button('record-size'), sizePanel: menus.recordSize,
      transport: {
        startRecording: startRecording.bind(transport),
        stopRecording: stopRecording.bind(transport),
        recordings: recordings?.bind(transport),
      },
      device: () => stream.device, can: () => can(), onSaved: options.onSaved, onPick: (take) => input.takeNext(take), onPart: mark,
      gif: readSettings && (async () => {
        const { settings: all } = await readSettings.call(transport)
        const [width, fps] = ['recording.gif_width', 'recording.gif_fps'].map((path) => all.find((one) => one.path === path)?.value)
        return typeof width === 'number' && typeof fps === 'number' ? { width, fps } : null
      }),
    })
    : null
  const looks = changeDevice && { root: el, layers, note, icon, changeDevice: changeDevice.bind(transport) }
  const display: DisplayMenu | null = looks
    ? createDisplayMenu({ ...looks, toggle: button('display'), panel: menus.display }) : null
  /** Where the device is, loaded the first time it is opened. */
  let where: PlaceMenu | null = null
  async function openWhere(from?: HTMLElement): Promise<void> {
    const places = await loadPlaces(el).catch(() => null)
    if (!places) return note.sayText(NOT_LOADED)
    where ??= places.createPlaceMenu({ ...looks!, toggle: button('where'), panel: menus.where })
    where.open(from)
  }

  const told = (view: SettingsView) => {
    options.onSettings(view)
    return view
  }
  const settings: SettingsPanel | null = readSettings && changeSettings
    ? createSettings({
      root: el, toggle: button('settings'), panel: options.settingsPanel, layers, icon,
      transport: {
        settings: () => readSettings.call(transport).then(told),
        changeSettings: (change) => changeSettings.call(transport, change).then(told),
      },
      tell: (message) => note.sayText(message),
    })
    : null

  const { touch, setUpTouch } = transport
  const touchSetup: TouchSetupControl | null = touch && setUpTouch
    ? createTouchSetup({
      root: el, icon, layers, transport: { touch: touch.bind(transport), setUpTouch: setUpTouch.bind(transport) },
      onChange: () => stand(), tell: (message) => note.sayText(message),
    })
    : null

  const picker = createPopover({
    root: el, toggle: button('devices'), panel: menus.picker, layers, onClose: () => { menus.picker.innerHTML = '' },
  })
  const more = createPopover({
    root: el, toggle: button('more'), panel: menus.more, layers, onClose: () => { menus.more.innerHTML = '' },
  })

  /** Fill the open list of devices, or say why there is none. */
  async function list(): Promise<void> {
    menus.picker.innerHTML = `${headMarkup(DEVICES)}<p class="smv-picker-note">Looking for devices…</p>`
    picker.place()
    let choices: DeviceChoice[]
    try {
      choices = await open.list()
    } catch (err) {
      if (picker.isOpen) {
        const message = (err as Error).message || 'The devices could not be listed.'
        menus.picker.innerHTML = `<p class="smv-picker-note">${escapeHTML(message)}</p>`
      }
      return
    }
    if (!picker.isOpen) return
    menus.picker.innerHTML = pickerMarkup(choices, stream.device, icon)
    picker.place()
    picker.focusItem('checked')
  }

  function openPicker(from: HTMLElement): void {
    if (picker.isOpen) return picker.close('toggle')
    settings?.close()
    picker.open(from)
    void list()
  }

  function letGo(shutdown: boolean): void {
    input.flushTyped()
    const words = shutdown ? said.stopped(stream.device) : said.letGo(stream.device)
    stream.end(words)
    if (!shutdown) {
      toast.tell({ title: `${words.title}. ${words.more!.slice(0, -1)}`, way: { label: 'Show it again', press: () => stream.restart() } })
    }
    void transport.stop(shutdown).catch(() => undefined)
  }

  /** Type what was copied on this computer into the device. */
  async function paste(): Promise<void> {
    let text: string
    try {
      text = await navigator.clipboard.readText()
    } catch {
      note.sayText('This page may not read what you copied. Allow it in the browser, or press the keys to paste.')
      return
    }
    if (!text) return note.sayText('Nothing is copied.')
    input.flushTyped()
    for (let at = 0; at < text.length; at += TEXT_MAX_CHARS) {
      if (!stream.send({ type: 'text', text: text.slice(at, at + TEXT_MAX_CHARS) })) {
        return note.sayText('That did not reach the device: its screen is not connected.')
      }
    }
  }

  /** Do what takes the device a moment, once at a time, and say when it could not. */
  async function ask<T>(action: 'turn' | 'picture', call: () => Promise<T>, then?: (answer: T) => void): Promise<void> {
    const pressed = button(action)
    if (pressed.disabled) return
    pressed.disabled = true
    try {
      const answer = await call()
      then?.(answer)
    } catch (error) {
      note.sayText((error as Error).message || 'The device did not do that.')
    } finally {
      pressed.disabled = false
    }
  }

  /** Copy what helps at the terminal; the button says that it is. */
  async function copy(pressed: HTMLElement): Promise<void> {
    const label = pressed.textContent
    try {
      await navigator.clipboard.writeText(pressed.dataset.smvCopy!)
      pressed.textContent = 'Copied'
      window.setTimeout(() => { pressed.textContent = label }, COPIED_MS)
    } catch {
      note.sayText(`This page may not copy. Type it: ${pressed.dataset.smvCopy}`)
    }
  }

  /** Change the one setting that keeps the device away, and start again -- or show it, where it takes more than a press. */
  async function change({ smvPath: path = '', smvValue: value = '' }: DOMStringMap): Promise<void> {
    try {
      await changeSettings!.call(transport, {
        target: 'scope', set: [{ path, value: JSON.parse(value) as SettingValue }], unset: [], confirmation: null,
      }).then(told)
    } catch {
      return void settings!.show(path.includes('.') ? path.split('.')[0] : 'general')
    }
    stream.restart()
  }

  /** Shut a simulator down and start it again: what it does not take any more it then does. */
  async function restart(): Promise<void> {
    input.flushTyped()
    note.hide()
    stream.end(said.starting(stream.device!.name))
    await transport.stop(true).catch(() => undefined)
    stream.restart()
  }

  const actions: Record<string, (target: HTMLElement) => void> = {
    appearance() {
      if (!stream.send({ type: 'appearance', mode: dark ? 'light' : 'dark' })) return
      dark = !dark
      paint()
    },
    turn: () => void ask('turn', calls.turn!),
    picture: (from) => void ask('picture', calls.keepPicture!, (id) => {
      saved?.changed()
      options.onSaved?.({ id, kind: 'picture', file: id })
      toast.tell({ title: 'Picture taken', way: saved?.offered ? { label: 'Look at it', press: () => saved.look(id, from) } : undefined })
    }),
    devices: openPicker,
    which: openPicker,
    'look-again': () => void list(),
    display: (from) => display?.open(from),
    where: (from) => void openWhere(from),
    more(from) {
      if (more.isOpen) return more.close('toggle')
      more.open(from)
      menus.more.innerHTML = groupsMarkup(moreRows(moreState()), icon)
      more.place()
      more.focusItem('first')
    },
    beside: () => saved!.toggle(),
    'look-at-kept': (from) => recording!.look(from.dataset.smvKept!),
    'show-kept': (from) => saved!.show(from.dataset.smvKept!),
    'record-all': () => recording!.whole(),
    settings(from) {
      picker.close('toggle')
      void settings?.toggle(from)
    },
    mode(from) {
      picker.close('toggle')
      const { device } = stream
      if (device && touchSetup && couldBeTouched({ device, hello })) void touchSetup.open(from, device)
      // Where what would let the device be touched is set.
      else void settings?.show(sectionOf(device))
    },
    'settings-at': (from) => void settings?.show(from.dataset.smvSection!),
    'set-up-touch': () => void (touchSetup ? touchSetup.again() : stream.restart()),
    change: (from) => void change(from.dataset),
    copy: (from) => void copy(from),
    restart: () => void restart(),
    show: () => options.onShow(),
    paste: () => void paste(),
    'use-for-project': (target) => void open.useForProject(target.dataset.smvDevice!),
    follow: () => void open.show(null),
    shutdown: () => letGo(true),
    stop: () => letGo(false),
    place: () => options.onPlace?.(options.placement() === 'dock' ? 'window' : 'dock'),
    start: () => stream.restart(),
    zoom: () => stage.setBigger(!stage.bigger),
    close: () => options.onClose?.(),
    host: (target) => options.actions!.find((one) => one.id === target.dataset.smvHost)!.run(null),
  }

  function onClick(event: Event): void {
    const target = (event.target as HTMLElement).closest<HTMLElement>('[data-smv], [data-smv-udid], [data-smv-page]')
    if (!target || target.getAttribute('aria-disabled') === 'true') return
    const { smv: action, smvUdid: udid } = target.dataset
    // What a row behind the dots opens stands at the dots, which are still there when the row is not.
    const behind = menus.more.contains(target)
    if (behind) more.close('chosen')
    if (udid !== undefined) {
      picker.close('chosen')
      void open.pick(udid)
    } else if (action !== undefined && PRESSED.has(action)) {
      stream.send({ type: 'button', name: action as PanelButton })
    } else if (action !== undefined) {
      actions[action]?.(behind && !target.dataset.smvDevice && !target.dataset.smvHost ? button('more') : target)
    }
  }
  el.addEventListener('click', onClick)

  const capabilities = (): readonly Capability[] | null => hello?.capabilities ?? null
  const barState = (): BarState => ({ device: stream.device, capabilities: capabilities(), narrow: options.narrow(), dark, calls })

  function moreState(): Parameters<typeof moreRows>[0] {
    const state = barState()
    const placement = options.placement()
    return {
      ...state,
      buttons: pressable(state).more,
      menus: { display: display?.offered ?? false, where: !button('where').hidden, settings: settings !== null },
      turn: calls.turn !== undefined && button('turn').hasAttribute('hidden'),
      clipboard: typeof navigator.clipboard?.readText === 'function',
      tab: open.many ? { pinned: open.pinned, own: open.own } : null,
      place: placement === 'page' || !options.onPlace ? null : placement === 'dock' ? 'window' : 'dock',
      pageHref: placement === 'page' ? null : options.pageHref ?? null,
      actions: options.actions ?? [],
    }
  }

  /** What can be offered here, for what the view says. */
  const can = (): Offers => ({
    settings: settings !== null, pick: hello === null || hello.capabilities.includes('device_list'), beside: open.many,
    terminal: options.terminal ?? false, mac: onThisMac(),
  })

  /** Say what is so of the device while its picture is there. */
  function stand(): void {
    const device = stream.open ? stream.device : null
    touchSetup?.follow(couldBeTouched({ device, hello }) ? device : null)
    const standing = standingOf({
      device, hello, encoding: stream.encoding, decodes: options.decodes(), touch: touchSetup?.setup ?? null, can: can(),
    })
    note.stand(standing?.key ?? '', standing?.words ?? null)
  }

  /** An agent works on a real device that somebody may have in their hand: said once for each. */
  function askWhoHolds(): void {
    const { device } = stream
    const key = `${device?.udid}:hold`
    if (!working || !isReal(device) || putAway.has(key)) return
    putAway.add(key)
    note.say(said.youHold(device))
  }

  /** What would let the device be touched stays within reach where the note does not say it. */
  function paintMode(): void {
    const { device } = stream
    const looks = device?.state === 'ready' && hello !== null
      && (!hello.capabilities.includes('input_touch') || couldBeTouched({ device, hello }))
    mode.hidden = standingShown || !looks
    mode.textContent = isReal(device) || device?.kind === 'android' ? 'Set up touch' : 'View only'
    mode.title = hello?.fallback_reason ?? ''
  }

  function paint(): void {
    const { device } = stream
    const narrow = options.narrow()
    const can = device?.state === 'ready' ? capabilities() ?? [] : []
    recording?.offer(can.includes('record'), can.includes('element_tree'))
    // A simulator's motion is not the viewer's to reduce; any other device's is.
    display?.offer(can, device !== null && device.kind !== 'simulator')
    button('where').hidden = !looks || !can.includes('location')
    if (button('where').hidden) where?.close()
    bar.paint(barState())
    foot.paint({ device, capabilities: capabilities(), own: open.own, narrow })
    top.paint(open.all, open.shown, open.many && !narrow)
    const lists = hello === null || hello.capabilities.includes('device_list')
    if (!lists) button('devices').hidden = true
    button('which').disabled = !lists
    button('settings').hidden = settings === null || narrow
    button('close').hidden = !options.onClose
    button('beside').hidden = !saved?.offered
    button('beside').innerHTML = icon(narrow ? 'sliders' : 'dock')
    el.dataset.placement = options.placement()
    stand()
    askWhoHolds()
  }
  paint()

  return {
    paint,
    applyStart: (scope) => open.isOwn(scope.default_udid ?? null),
    applyHello(next) {
      hello = next
      paint()
    },
    applyDevice(device) {
      // The device says whether it is dark -- after a reconnect, a switch, or another viewer's or an agent's change.
      // An older server does not, and the button keeps what this viewer last set.
      const appearance = device?.appearance
      if (appearance === 'dark' || appearance === 'light') dark = appearance === 'dark'
      recording?.applyDevice(device)
      open.stands(device)
    },
    tell: (message) => note.sayText(message),
    hear: (reason) => note.say(wordsOf(reason, stream.device, can()) ?? said.plainly(reason.text)),
    agentActs(on) {
      working = on
      askWhoHolds()
    },
    can,
    get shown() {
      return open.shown
    },
    devices: () => open.list(),
    destroy() {
      el.removeEventListener('click', onClick)
      picker.destroy()
      more.destroy()
      top.destroy()
      bar.destroy()
      settings?.destroy()
      recording?.destroy()
      saved?.destroy()
      toast.destroy()
      display?.destroy()
      where?.destroy()
      touchSetup?.destroy()
      note.destroy()
    },
  }
}
