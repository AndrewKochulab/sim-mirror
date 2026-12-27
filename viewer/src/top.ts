// SPDX-License-Identifier: Apache-2.0
/**
 * The top of the view: which devices are open, who works on the one shown, how long it has been recorded, and the
 * settings.
 *
 * With room, and through a transport that can show any of the scope's devices, each device a person opened here has a tab,
 * and the plus opens another. A tab is only what this view shows: closing one lets nothing go. In a narrow view, or one
 * that shows one device, its name stands there and opens the same list.
 */
import { escapeHTML } from './escape'
import type { IconName, IconRenderer } from './icons'
import type { Connection, Device, DeviceKind, DeviceState } from './protocol.generated'
import { shapeOf } from './stage'

/** A device open in this view. */
export interface OpenDevice {
  /** The device this tab shows, by UDID; null for the one that follows the scope's own. */
  pin: string | null
  /** The device it was last seen to be. */
  udid: string | null
  name: string
  kind: DeviceKind | null
  connection: Connection | null
  tablet: boolean
  state: DeviceState
  recording: boolean
}

export const NO_NAME = 'iOS Simulator'

/** What a tab says of a device: how the server last described it. */
export function opened(pin: string | null, device: Device | null): OpenDevice {
  return {
    pin, udid: device?.udid ?? pin, name: device?.name ?? NO_NAME, kind: device?.kind ?? null,
    connection: device?.connection ?? null,
    tablet: device?.screen ? shapeOf(device, device.screen.points) === 'tablet' : false,
    state: device?.state ?? 'stopped', recording: Boolean(device?.recording),
  }
}

export function topMarkup(icon: IconRenderer): string {
  const button = (action: string, name: IconName, title: string, extra = '') =>
    `<button type="button" class="smv-icon" data-smv="${action}" title="${title}" aria-label="${title}"${extra}>`
    + `${icon(name)}</button>`
  return `<header class="smv-top" part="top">
      <span class="smv-mark" data-smv-tabbed>${icon('devices_all')}</span>
      <div class="smv-open" role="tablist" aria-label="Open devices" data-smv-tabs data-smv-tabbed></div>
      ${button('devices', 'plus', 'Open another device', ' data-smv-tabbed aria-haspopup="menu" aria-expanded="false"')}
      <button type="button" class="smv-one" data-smv="which" title="Which device" aria-haspopup="menu"
         aria-expanded="false" hidden><i class="smv-dot" data-smv-dot></i><strong data-smv-name>${NO_NAME}</strong>${icon('down')}</button>
      <span class="smv-spacer"></span>
      <span class="smv-rec" data-smv-rec hidden></span>
      <div class="smv-badge" data-smv-badge hidden></div>
      ${button('settings', 'settings', 'Settings', ' aria-haspopup="dialog" aria-expanded="false" hidden')}
      ${button('beside', 'dock', 'Beside the device', ' aria-pressed="false" hidden')}
      ${button('close', 'close', 'Close')}
    </header>`
}

/** What a dot beside a name says: it is there, it is on its way, it failed, it is recorded, or none of these. */
export function dotOf(device: Pick<OpenDevice, 'state' | 'recording'>): 'on' | 'going' | 'bad' | 'recorded' | 'off' {
  if (device.recording) return 'recorded'
  return ({ ready: 'on', booting: 'going', stalled: 'going', failed: 'bad', stopped: 'off' } as const)[device.state]
}

function tabMarkup(device: OpenDevice, on: boolean, alone: boolean, icon: IconRenderer): string {
  const name = escapeHTML(device.name)
  const key = escapeHTML(device.pin ?? '')
  return `<div class="smv-opened"${on ? ' data-on' : ''}>`
    + `<button type="button" role="tab" aria-selected="${on}" tabindex="${on ? 0 : -1}" title="${name}" data-smv-tab="${key}">`
    + `${icon(device.kind === 'mac' ? 'window' : device.tablet ? 'tablet' : 'devices')}<span>${name}</span>`
    + `<i class="smv-dot" data-dot="${dotOf(device)}"></i></button>`
    + (alone ? '' : `<button type="button" class="smv-icon" data-smv-untab="${key}" title="Close ${name}"`
      + ` aria-label="Close ${name}">${icon('close')}</button>`)
    + '</div>'
}

export interface TopOptions {
  el: HTMLElement
  icon: IconRenderer
  /** Show the device of this tab. */
  onTab(pin: string | null): void
  /** Close this tab. */
  onUntab(pin: string | null): void
}

export interface Top {
  /** The devices open here and which of them is shown; as tabs, or as the one's name. */
  paint(devices: readonly OpenDevice[], shown: OpenDevice, tabbed: boolean): void
  destroy(): void
}

export function createTop({ el, icon, onTab, onUntab }: TopOptions): Top {
  const q = <T extends Element>(selector: string) => el.querySelector<T>(selector)!
  const tabs = q<HTMLElement>('[data-smv-tabs]')
  const name = q<HTMLElement>('[data-smv-name]')
  const dot = q<HTMLElement>('[data-smv-dot]')
  let drawn = ''

  const pinOf = (value: string) => value || null

  const onClick = (event: Event) => {
    const target = (event.target as HTMLElement).closest<HTMLElement>('[data-smv-tab], [data-smv-untab]')
    if (target?.dataset.smvTab !== undefined) onTab(pinOf(target.dataset.smvTab))
    else if (target) onUntab(pinOf(target.dataset.smvUntab!))
  }
  /** The arrows walk the tabs and show each, as tabs do; Delete closes the one there. */
  const onKey = (event: KeyboardEvent) => {
    const all = [...tabs.querySelectorAll<HTMLElement>('[role="tab"]')]
    const at = all.indexOf((event.target as HTMLElement).closest<HTMLElement>('[role="tab"]')!)
    if (at < 0) return
    const to = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: all.length - 1 }[event.key]
    if (to !== undefined) {
      event.preventDefault()
      const pin = all[(to + all.length) % all.length].dataset.smvTab!
      onTab(pinOf(pin))
      tabs.querySelector<HTMLElement>('[aria-selected="true"]')?.focus()
    } else if (event.key === 'Delete' && all.length > 1) {
      event.preventDefault()
      onUntab(pinOf(all[at].dataset.smvTab!))
      tabs.querySelector<HTMLElement>('[aria-selected="true"]')?.focus()
    }
  }
  tabs.addEventListener('click', onClick)
  tabs.addEventListener('keydown', onKey)

  return {
    paint(devices, shown, tabbed) {
      for (const part of el.querySelectorAll<HTMLElement>('[data-smv-tabbed]')) part.hidden = !tabbed
      q<HTMLElement>('[data-smv="which"]').hidden = tabbed
      name.textContent = shown.name
      dot.dataset.dot = dotOf(shown)
      const markup = tabbed
        ? devices.map((device) => tabMarkup(device, device.pin === shown.pin, devices.length === 1, icon)).join('') : ''
      // Drawn again only when it changed: a tab under the pointer or the keyboard stays the same element.
      if (markup !== drawn) {
        const root = tabs.getRootNode() as Document | ShadowRoot
        const held = tabs.contains(root.activeElement)
        tabs.innerHTML = markup
        if (held) tabs.querySelector<HTMLElement>('[aria-selected="true"]')?.focus()
      }
      drawn = markup
    },
    destroy() {
      tabs.removeEventListener('click', onClick)
      tabs.removeEventListener('keydown', onKey)
    },
  }
}
