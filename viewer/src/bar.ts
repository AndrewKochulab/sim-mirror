// SPDX-License-Identifier: Apache-2.0
/**
 * The bar under the device: what a hand does often. The device's own buttons, a picture and a recording of it, how it looks
 * and where it is, and everything else behind the dots. What the device cannot do is not there, nor what the transport
 * has no call for; a narrow view keeps what matters most and has the rest behind the dots too.
 */
import { buttonsOf } from './device-kind'
import type { IconName, IconRenderer } from './icons'
import type { Capability, Device, PanelButton } from './protocol.generated'

/** The device's own buttons the bar offers, in its order, with what each is called. */
export const BAR_BUTTONS: ReadonlyArray<[button: PanelButton & IconName, title: string]> = [
  ['back', 'Back'], ['home', 'Home'], ['app_switch', 'Recent apps'], ['lock', 'Lock'],
  ['volume_down', 'Volume down'], ['volume_up', 'Volume up'],
]
/** Those a narrow view keeps in the bar, on a device that has more than an iPhone. */
const KEPT_NARROW: readonly PanelButton[] = ['back', 'home', 'app_switch']

/** What a hand does through calls of its own, each there only when the transport has it. */
export interface HandCalls {
  /** Turn the device a quarter to the left. */
  turn?(): Promise<unknown>
  /** Take a picture of its screen and keep it, answering its id among what is kept. */
  keepPicture?(): Promise<string>
}

export function barMarkup(icon: IconRenderer): string {
  const button = (action: string, name: IconName, title: string, extra = '') =>
    `<button type="button" class="smv-press" data-smv="${action}" title="${title}" aria-label="${title}"${extra}>`
    + `${icon(name)}</button>`
  const menu = ' aria-haspopup="menu" aria-expanded="false"'
  // Home and Lock until the device says which it has: what a viewer of an older server always showed.
  const pressed = BAR_BUTTONS.map(([name, title]) =>
    button(name, name, title, name === 'home' || name === 'lock' ? '' : ' hidden')).join('')
  return `<div class="smv-bar" part="bar" role="toolbar" aria-label="The device" data-smv-bar>
        <div class="smv-group">${pressed}${button('turn', 'rotate', 'Turn it', ' hidden')}</div>
        <div class="smv-group">
          ${button('picture', 'camera', 'Take a picture', ' hidden')}
          ${button('record', 'record', 'Record', ' aria-pressed="false" hidden')}
          <button type="button" class="smv-press smv-size" data-smv="record-size" title="How it is recorded"
             aria-label="How it is recorded"${menu} hidden></button>
        </div>
        <div class="smv-group" data-smv-wide>
          ${button('appearance', 'moon', 'Make it dark')}
          ${button('display', 'contrast', 'How it looks', `${menu} hidden`)}
          ${button('where', 'place', 'Where it is', `${menu} hidden`)}
        </div>
        <div class="smv-group">${button('more', 'more', 'More', menu)}</div>
      </div>`
}

/** What the bar has to know to say what is there. */
export interface BarState {
  device: Device | null
  /** What the device's connector can do; null while the server has not said. */
  capabilities: readonly Capability[] | null
  narrow: boolean
  dark: boolean
  calls: HandCalls
}

/** The device's buttons it can press now, in the bar or -- in a narrow view -- behind the dots. */
export function pressable({ device, capabilities, narrow }: BarState): { bar: PanelButton[]; more: PanelButton[] } {
  const can = capabilities === null || capabilities.includes('input_button')
  const has = can ? BAR_BUTTONS.map(([button]) => button).filter((button) => buttonsOf(device).includes(button)) : []
  const few = !narrow || !has.includes('back')
  return {
    bar: has.filter((button) => few || KEPT_NARROW.includes(button)),
    more: has.filter((button) => !few && !KEPT_NARROW.includes(button)),
  }
}

export interface Bar {
  paint(state: BarState): void
  destroy(): void
}

export function createBar(el: HTMLElement, icon: IconRenderer): Bar {
  const bar = el.querySelector<HTMLElement>('[data-smv-bar]')!
  const button = (action: string) => bar.querySelector<HTMLButtonElement>(`[data-smv="${action}"]`)!

  /** The arrows walk the bar, as they do any toolbar; Tab goes through it as through any buttons. */
  const onKey = (event: KeyboardEvent) => {
    const all = [...bar.querySelectorAll<HTMLButtonElement>('button')]
      .filter((one) => !one.disabled && !one.closest('[hidden]'))
    const at = all.indexOf((event.target as HTMLElement).closest('button')!)
    const to = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: all.length - 1 }[event.key]
    if (at < 0 || to === undefined) return
    event.preventDefault()
    all[(to + all.length) % all.length].focus()
  }
  bar.addEventListener('keydown', onKey)

  return {
    paint(state) {
      const { device, capabilities, narrow, dark, calls } = state
      const ready = device?.state === 'ready'
      const can = (capability: Capability) => ready && (capabilities === null || capabilities.includes(capability))
      const shown = pressable(state).bar
      for (const [name] of BAR_BUTTONS) button(name).hidden = !ready || !shown.includes(name)
      button('turn').hidden = !can('rotate') || !calls.turn || (narrow && shown.includes('back'))
      button('picture').hidden = !can('screenshot') || !calls.keepPicture
      const appearance = button('appearance')
      appearance.hidden = !can('appearance')
      appearance.setAttribute('aria-pressed', String(dark))
      appearance.title = dark ? 'Make it light' : 'Make it dark'
      appearance.setAttribute('aria-label', appearance.title)
      appearance.innerHTML = icon(dark ? 'sun' : 'moon')
      // One group for three buttons whose menus say for themselves whether they are there.
      bar.querySelector<HTMLElement>('[data-smv-wide]')!.hidden = narrow || !ready
      for (const group of bar.children) (group as HTMLElement).toggleAttribute('data-ready', ready)
    },
    destroy: () => bar.removeEventListener('keydown', onKey),
  }
}
