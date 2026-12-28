// SPDX-License-Identifier: Apache-2.0
/**
 * What the viewer says about the device: how it stands in the foot, what an agent is doing or the device is busy with,
 * which app in front shares its view hierarchy through SimMirror's debug SDK, and -- while there is no picture -- why,
 * with a way on. That stands on the device's own dark screen, or, where there is no device to draw, on the empty stage.
 */
import { textOn } from './agent-cursor'
import { deviceNoun } from './device-kind'
import { escapeHTML } from './escape'
import type { IconRenderer } from './icons'
import { DEVICE_STATES, type Device, type DeviceState, type ReasonAbout, type ReasonCode } from './protocol.generated'
import { said, TAKES_LONGER, wordsOf, type Offers, type Words } from './reasons'
import { titleMarkup, waysMarkup } from './words-markup'

export const STATE_LABELS: Readonly<Record<DeviceState, string>> = {
  booting: 'Starting', ready: 'Ready', stalled: 'Connecting again', failed: 'Could not start', stopped: 'Stopped',
}
const BOOT_TICK_MS = 1000
/** How long most starts take: the line is most of the way there by then, and never says it is done. */
const BOOT_MS = 12_000

/** A device and, where the server said so, which reason keeps it from being ready. An older server says neither. */
export type Standing = Device & { code?: ReasonCode | null; about?: ReasonAbout | null }

/** Text as a sentence, so another can follow it: ending as it does, or with a full stop. A server's reasons -- a close
 * code's, a device's -- may end either way. */
export function sentence(text: string): string {
  const trimmed = text.trim()
  return /[.!?…]$/.test(trimmed) ? trimmed : `${trimmed}.`
}

export interface StatusParts {
  canvas: HTMLCanvasElement
  /** The stage, which has no device while `blank` is there. */
  stage: HTMLElement
  /** On the device's screen, in place of its picture. */
  screen: HTMLElement
  /** On the stage, in place of the device. */
  blank: HTMLElement
  badge: HTMLElement
  state: HTMLElement
  app: HTMLElement
}

export interface StatusOptions {
  icon: IconRenderer
  can(): Offers
}

export interface StatusView {
  /** Whether the mark is the one of a device that is on, also while it cannot be shown. */
  readonly on: boolean
  /** Say why there is no picture, with a way on, or, given null, show it. */
  say(words: Words | null): void
  /** A start was asked for, or is under way since `began`. */
  starting(device: Device | null, began?: number): void
  /** How it stands, in the foot; `label` in place of the state's own. */
  showState(state: DeviceState, label?: string): void
  applyDevice(device: Standing | null): void
  /** An agent is using the device, by this title, doing this -- '' when it says nothing more -- and drawn in this colour
   * ('' for the viewer's own, `--sim-mirror-cursor`); null when none is. The pill is that colour too. */
  setAgent(title: string | null, activity?: string, color?: string): void
  stopBootTimer(): void
}

/** A device's state from the screen socket, checked -- or null for anything that is not one. */
export function readDevice(message: Record<string, unknown>): Standing | null {
  const valid = typeof message.udid === 'string' && typeof message.name === 'string'
    && (DEVICE_STATES as readonly unknown[]).includes(message.state)
  return valid ? (message as unknown as Standing) : null
}

export function createStatusView(parts: StatusParts, { icon, can }: StatusOptions): StatusView {
  let device: Standing | null = null
  let agent: string | null = null
  let doing = ''
  let hue = ''
  const activity = document.createElement('span')
  activity.className = 'smv-agent-activity'
  let bootTimer: number | null = null

  /** Who is using the device and what it is doing now -- or that it is, until it says -- else what it is busy with. The
   * agent's name is kept whole in the pill's tooltip, however the pill is cut to fit. */
  function paintBadge(): void {
    const using = agent ? `${agent} is using this device` : ''
    const busy = device?.busy ? `Busy: ${device.busy}` : ''
    if (agent) {
      activity.textContent = doing ? ` · ${doing}` : ' is using this device'
      parts.badge.replaceChildren(agent, activity)
    } else {
      parts.badge.textContent = busy
    }
    parts.badge.title = using
    parts.badge.hidden = !agent && !busy
    // The agent's pill is the colour of its pointer; what the device is busy with keeps the accent.
    parts.badge.classList.toggle('is-agent', agent !== null)
    if (agent !== null && hue) {
      parts.badge.style.setProperty('--ac-color', hue)
      parts.badge.style.setProperty('--ac-text', textOn(hue))
    } else {
      parts.badge.style.removeProperty('--ac-color')
      parts.badge.style.removeProperty('--ac-text')
    }
  }

  /** The app sharing its view hierarchy, by the name the app gives: always set as text, never as markup. */
  function paintApp(): void {
    const shared = device?.app_hierarchy ?? null
    const told = shared
      ? `${shared.name} (${shared.bundle_id}) shares its view hierarchy through SimMirror's SDK ${shared.sdk_version}`
      : ''
    parts.app.hidden = shared === null
    parts.app.textContent = shared ? `${shared.name} · SDK` : ''
    parts.app.title = told
    if (shared) parts.app.setAttribute('aria-label', told)
    else parts.app.removeAttribute('aria-label')
  }

  function say(words: Words | null): void {
    const blank = words?.blank ? words : null
    const screen = words?.blank ? null : words
    parts.canvas.hidden = words !== null
    parts.stage.toggleAttribute('data-blank', blank !== null)
    parts.blank.hidden = blank === null
    parts.blank.innerHTML = blank === null ? '' : `${icon(blank.icon)}${titleMarkup(blank)}<p>${escapeHTML(blank.more)}</p>`
      + `${blank.command ? `<code>${escapeHTML(blank.command)}</code>` : ''}${waysMarkup(blank)}`
    parts.screen.hidden = screen === null
    // What counts up is not read out each time it does.
    parts.screen.innerHTML = screen === null ? ''
      : `${screen.going === 'line' ? '<i class="smv-line"><u></u></i>' : screen.going ? '<i class="smv-spin"></i>' : ''}`
        + `${titleMarkup(screen)}<span${screen.going === 'line' ? ' aria-live="off"' : ''}>${escapeHTML(screen.more)}</span>`
        + waysMarkup(screen)
    if (!words?.foot) return
    parts.state.textContent = words.foot
    // It waits for something, or for somebody: that is no failure.
    if (words.on) parts.state.dataset.state = 'ready'
    else if (parts.state.dataset.state === 'failed') parts.state.dataset.state = 'stopped'
  }

  function stopBootTimer(): void {
    if (bootTimer !== null) window.clearInterval(bootTimer)
    bootTimer = null
  }

  function starting(next: Device | null, began?: number): void {
    stopBootTimer()
    showState('booting')
    say(said.starting(next?.name ?? `the ${deviceNoun(next)}`))
    if (began === undefined) return
    const more = parts.screen.querySelector('span')!
    const line = parts.screen.querySelector<HTMLElement>('.smv-line u')!
    const tick = () => {
      const passed = Math.max(0, Date.now() - began)
      more.textContent = `${Math.round(passed / 1000)} s. ${TAKES_LONGER}`
      line.style.transform = `scaleX(${(1 - Math.exp((-2 * (passed + BOOT_TICK_MS)) / BOOT_MS)).toFixed(3)})`
    }
    tick()
    bootTimer = window.setInterval(tick, BOOT_TICK_MS)
  }

  function showState(state: DeviceState, label: string = STATE_LABELS[state]): void {
    parts.state.dataset.state = state
    parts.state.textContent = label
  }

  function applyDevice(next: Standing | null): void {
    device = next
    stopBootTimer()
    showState(next?.state ?? 'stopped')
    paintBadge()
    paintApp()
    if (!next) return
    const why = next.reason ? wordsOf({ text: next.reason, code: next.code, about: next.about }, next, can()) : null
    if (next.state === 'ready') say(null)
    else if (next.state === 'booting') starting(next, Date.now() - next.since_ms)
    else if (next.state === 'stalled') {
      say(said.lost(next.code === 'unplugged' ? 'The cable came out.' : why?.title ?? sentence(next.reason || 'It stopped answering')))
    } else if (next.state === 'failed') say(why ?? said.failed(next.reason || `The ${deviceNoun(next)} ended while it started.`))
    else say(why ?? said.stopped(next))
  }

  return {
    get on() {
      return parts.state.dataset.state === 'ready'
    },
    say,
    starting,
    showState,
    applyDevice,
    setAgent(title, activity = '', color = '') {
      agent = title
      doing = title === null ? '' : activity
      hue = title === null ? '' : color
      paintBadge()
    },
    stopBootTimer,
  }
}
