// SPDX-License-Identifier: Apache-2.0
/**
 * The foot under the device: how it stands and what it is, whether a person can only look at it, and how large it is
 * drawn -- which a press makes larger than the room, and fits in again.
 */
import { connectionLabel } from './device-kind'
import type { IconRenderer } from './icons'
import type { Capability, Device } from './protocol.generated'
import { STATE_LABELS } from './status-view'

export function footMarkup(icon: IconRenderer): string {
  return `<footer class="smv-foot" part="foot">
        <span class="smv-state" data-smv-state data-state="stopped">${STATE_LABELS.stopped}</span>
        <span class="smv-glyph" aria-hidden="true">${icon('done')}${icon('failed')}${icon('off')}<i class="smv-spin"></i></span>
        <span data-smv-look-only hidden>you can only look</span>
        <button type="button" class="smv-mode" data-smv="mode" data-smv-mode hidden>Set up touch</button>
        <span class="smv-dim" data-smv-what hidden></span>
        <span class="smv-dim" data-smv-own hidden>The project’s device</span>
        <span class="smv-app" data-smv-app hidden></span>
        <span class="smv-spacer"></span>
        <button type="button" class="smv-zoom" data-smv="zoom" hidden></button>
      </footer>`
}

/** What a device is, in the foot's words: `simulator`, `emulator`, `phone on USB`, `on Wi-Fi`, `Mac app`. */
export function whatItIs(device: Pick<Device, 'kind' | 'connection'>): string {
  if (device.kind === 'mac') return 'Mac app'
  const reached = connectionLabel(device.connection)
  if (device.kind === 'physical') return device.connection ? `on ${reached}` : reached.toLowerCase()
  if (device.kind === 'android') return device.connection ? `phone on ${reached}` : 'emulator'
  return 'simulator'
}

export interface FootState {
  device: Device | null
  capabilities: readonly Capability[] | null
  /** The scope's own device, when the server said which. */
  own: string | null
  narrow: boolean
}

export interface Foot {
  paint(state: FootState): void
  /** How large the device is drawn, and whether a person made it larger than the room. */
  scaled(scale: number, bigger: boolean): void
}

export function createFoot(el: HTMLElement): Foot {
  const q = <T extends HTMLElement>(selector: string) => el.querySelector<T>(selector)!
  const zoom = q<HTMLButtonElement>('[data-smv="zoom"]')
  return {
    paint({ device, capabilities, own, narrow }) {
      const ready = device?.state === 'ready'
      const looks = ready && capabilities !== null && !capabilities.includes('input_touch')
      q('[data-smv-look-only]').hidden = !looks
      const what = q('[data-smv-what]')
      what.hidden = device === null || narrow
      what.textContent = device ? [device.runtime, whatItIs(device)].filter(Boolean).join(', ') : ''
      q('[data-smv-own]').hidden = narrow || device === null || own !== device.udid
      zoom.hidden = narrow || !ready
    },
    scaled(scale, bigger) {
      zoom.textContent = `${Math.round(scale * 100)}%`
      zoom.title = bigger ? 'Fit it in' : 'Make it bigger'
      zoom.setAttribute('aria-label', `${zoom.title}, now ${zoom.textContent}`)
    },
  }
}
