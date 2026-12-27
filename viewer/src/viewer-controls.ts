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
import { deviceNoun } from './device-kind'
import { pickerMarkup } from './device-picker'
import { createDisplayMenu, type DisplayMenu } from './display-menu'
import { escapeHTML } from './escape'
import type { Foot } from './foot'
import type { IconRenderer } from './icons'
import { groupsMarkup } from './menu'
import { moreRows } from './more-menu'
import { createNote } from './note'
import { createOpenDevices } from './open-devices'
import { createPlaceMenu, type PlaceMenu } from './place-menu'
import { createPopover, type Layers } from './popover'
import { createRecordingControl, type RecordingControl } from './recording-control'
import { createSettings } from './settings'
import type { SettingsPanel } from './settings-panel'
import type { Stage } from './stage'
import { createTop } from './top'
import { createTouchSetup, type TouchSetupControl } from './touch-setup'
import { TEXT_MAX_CHARS } from './protocol.generated'
import type { Capability, Device, DeviceChoice, PanelButton, ScopeStatus, ServerHello, SettingsView } from './protocol.generated'
import type { StatusView } from './status-view'
import type { SimMirrorTransport } from './transport'
import type { ViewerInput } from './viewer-input'
import type { ViewerStream } from './viewer-stream'

export type Placement = 'dock' | 'window' | 'page'

const PRESSED = new Set<string>(BAR_BUTTONS.map(([button]) => button))

export interface ControlsOptions {
  el: HTMLElement
  /** Where each menu is drawn. */
  menus: Record<'picker' | 'display' | 'where' | 'recordSize' | 'more', HTMLElement>
  /** The note over the screen. */
  note: HTMLElement
  /** Where the settings panel is drawn. */
  settingsPanel: HTMLElement
  transport: SimMirrorTransport & HandCalls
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
  /** The device this view shows instead of the scope's own, by UDID, as the view was made; null to follow its own. */
  device?: string | null
  /** Told when a person picks what this view shows: a device's UDID, or null to follow the scope's own again. */
  onDevice?(udid: string | null): void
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
  /** Say something over the screen without taking it away: input the device did not take. */
  tell(message: string): void
  destroy(): void
}

export function createControls(options: ControlsOptions): Controls {
  const { el, menus, transport, stream, status, input, stage, foot, icon, layers } = options
  const q = <T extends Element>(selector: string) => el.querySelector<T>(selector)!
  const button = (action: string) => q<HTMLButtonElement>(`[data-smv="${action}"]`)
  const note = createNote(options.note, icon)
  const bar = createBar(el, icon)
  // Bound, since a host's transport may be an object whose methods use `this`.
  const calls: HandCalls = { turn: transport.turn?.bind(transport), keepPicture: transport.keepPicture?.bind(transport) }
  let hello: ServerHello | null = null
  let dark = false

  const open = createOpenDevices({
    transport, stream, status, note, device: options.device, onDevice: options.onDevice, onChange: () => paint(),
  })
  const top = createTop({ el, icon, onTab: (pin) => void open.show(pin), onUntab: (pin) => open.close(pin) })

  const { startRecording, stopRecording, recordingFile, recordings, changeDevice } = transport
  const recording: RecordingControl | null = startRecording && stopRecording && recordingFile
    ? createRecordingControl({
      button: button('record'), clock: q('[data-smv-rec]'), noteEl: options.note, note, icon, root: el, layers,
      sizeToggle: button('record-size'), sizePanel: menus.recordSize,
      transport: {
        startRecording: startRecording.bind(transport),
        stopRecording: stopRecording.bind(transport),
        recordingFile: recordingFile.bind(transport),
        recordings: recordings?.bind(transport),
      },
    })
    : null
  const looks = changeDevice && { root: el, layers, note, icon, changeDevice: changeDevice.bind(transport) }
  const display: DisplayMenu | null = looks
    ? createDisplayMenu({ ...looks, toggle: button('display'), panel: menus.display }) : null
  const where: PlaceMenu | null = looks
    ? createPlaceMenu({ ...looks, toggle: button('where'), panel: menus.where }) : null

  const { settings: readSettings, changeSettings } = transport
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
      noteEl: options.note, note,
      transport: { touch: touch.bind(transport), setUpTouch: setUpTouch.bind(transport) },
      openSettings: settings
        ? () => void settings.show(stream.device?.kind === 'android' ? 'android' : 'real_devices') : undefined,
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
    menus.picker.innerHTML = '<p class="smv-picker-note">Looking for devices…</p>'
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
    const noun = deviceNoun(stream.device)
    stream.end(shutdown ? 'The device is shut down.'
      : noun === 'device' ? 'The device is let go, as it was.'
        : noun === 'emulator' ? 'The emulator is let go; it keeps running for next time.'
          : 'The simulator is let go; its device keeps running for next time.',
    'start')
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
  async function ask(action: 'turn' | 'picture', call: () => Promise<unknown>): Promise<void> {
    const pressed = button(action)
    if (pressed.disabled) return
    pressed.disabled = true
    try {
      const said = await call()
      if (typeof said === 'string') note.sayText(said)
    } catch (error) {
      note.sayText((error as Error).message || 'The device did not do that.')
    } finally {
      pressed.disabled = false
    }
  }

  const actions: Record<string, (target: HTMLElement) => void> = {
    appearance() {
      if (!stream.send({ type: 'appearance', mode: dark ? 'light' : 'dark' })) return
      dark = !dark
      paint()
    },
    turn: () => void ask('turn', calls.turn!),
    picture: () => void ask('picture', calls.keepPicture!),
    devices: openPicker,
    which: openPicker,
    'look-again': () => void list(),
    display: (from) => display?.open(from),
    where: (from) => where?.open(from),
    more(from) {
      if (more.isOpen) return more.close('toggle')
      more.open(from)
      menus.more.innerHTML = groupsMarkup(moreRows(moreState()), icon)
      more.place()
      more.focusItem('first')
    },
    settings(from) {
      picker.close('toggle')
      void settings?.toggle(from)
    },
    mode() {
      picker.close('toggle')
      const kind = stream.device?.kind
      if (kind !== undefined && kind !== 'simulator' && touchSetup) void touchSetup.open()
      // Where what would let the device be touched is set.
      else void settings?.show(kind === 'physical' ? 'real_devices' : kind === 'android' ? 'android' : 'connectors')
    },
    paste: () => void paste(),
    'use-for-project': (target) => void open.useForProject(target.dataset.smvDevice!),
    follow: () => void open.show(null),
    shutdown: () => letGo(true),
    stop: () => letGo(false),
    place: () => options.onPlace?.(options.placement() === 'dock' ? 'window' : 'dock'),
    start: () => stream.restart(),
    zoom: () => stage.setBigger(!stage.bigger),
    close: () => options.onClose?.(),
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
      actions[action]?.(behind && !target.dataset.smvDevice ? button('more') : target)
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
      menus: { display: display?.offered ?? false, where: where?.offered ?? false, settings: settings !== null },
      turn: calls.turn !== undefined && button('turn').hasAttribute('hidden'),
      clipboard: typeof navigator.clipboard?.readText === 'function',
      tab: open.many ? { pinned: open.pinned, own: open.own } : null,
      place: placement === 'page' || !options.onPlace ? null : placement === 'dock' ? 'window' : 'dock',
      pageHref: placement === 'page' ? null : options.pageHref ?? null,
    }
  }

  function paint(): void {
    const { device } = stream
    const narrow = options.narrow()
    const can = device?.state === 'ready' ? capabilities() ?? [] : []
    recording?.offer(can.includes('record'))
    // A simulator's motion is not the viewer's to reduce; any other device's is.
    display?.offer(can, device !== null && device.kind !== 'simulator')
    where?.offer(can.includes('location'))
    bar.paint(barState())
    foot.paint({ device, capabilities: capabilities(), own: open.own, narrow })
    top.paint(open.all, open.shown, open.many && !narrow)
    const lists = hello === null || hello.capabilities.includes('device_list')
    if (!lists) button('devices').hidden = true
    button('which').disabled = !lists
    button('settings').hidden = settings === null || narrow
    button('close').hidden = !options.onClose
    el.dataset.placement = options.placement()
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
    destroy() {
      el.removeEventListener('click', onClick)
      picker.destroy()
      more.destroy()
      top.destroy()
      bar.destroy()
      settings?.destroy()
      recording?.destroy()
      display?.destroy()
      where?.destroy()
      touchSetup?.destroy()
      note.destroy()
    },
  }
}
