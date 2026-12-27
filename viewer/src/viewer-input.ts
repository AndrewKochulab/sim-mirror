// SPDX-License-Identifier: Apache-2.0
/**
 * What a person does to the screen, sent as the protocol's input messages -- and nothing else.
 *
 * A finger's touches as shares of the screen, a named key, text: never an install, a launch or an address. Each is
 * sent only when the device's connector takes it, so a view-only mirror sends nothing. Moves and scrolls go at
 * most one every `MOVE_MS` -- timed, not painted, so a page whose window is hidden still sends them -- and a move still
 * waiting goes before the finger lifts. Typing goes in bursts, each one becoming a paste on the device, so a word is
 * one message, not five. Cmd/Ctrl+V is left to the browser, whose `paste` event is the only way to read the clipboard.
 *
 * Two fingers scrolling on a trackpad, or a mouse's wheel, are a finger dragged on a touch screen (`wheel-touch.ts`):
 * it scrolls either way, follows the trackpad's momentum, and goes back from the left edge. A macOS app takes the
 * wheel as a wheel. A pinch -- ctrl and the wheel in Chromium and Firefox, a gesture in Safari -- is two fingers
 * pinching around the pointer (`pinch-touch.ts`) on a device that takes two at once (`input_multitouch`), and is kept
 * from zooming the page over the screen; on any other the viewer says it cannot pinch, and sends nothing. Only a wheel
 * over the screen, or one that keeps fingers moving there, is taken from the page; anywhere else the page scrolls.
 *
 * While a menu is open over the screen (`blocked`) nothing is sent: a key typed there, or the press that closes the
 * menu, is meant for the menu.
 */
import { TEXT_MAX_CHARS, type Capability, type ClientInput, type KeyName } from './protocol.generated'
import type { ScreenCanvas } from './screen-canvas'
import { createPinchTouch, type At, type Two } from './pinch-touch'
import { createWheelTouch } from './wheel-touch'

/** The keys that reach the device by name, from `KeyboardEvent.key` to what the protocol calls them. */
export const KEY_MAP: Readonly<Record<string, KeyName>> = {
  Enter: 'return', Escape: 'escape', Backspace: 'delete', Tab: 'tab',
  ArrowRight: 'right', ArrowLeft: 'left', ArrowDown: 'down', ArrowUp: 'up',
}
export const TYPE_SETTLE_MS = 120
/** The least time between two moves, or two scrolls, sent: about a frame at 60 Hz. */
export const MOVE_MS = 16

/** A share of the screen, to four places: enough for a point, and a short message. */
const share = (value: number): number => Math.round(value * 10000) / 10000

export interface InputOptions {
  canvas: HTMLCanvasElement
  screen: ScreenCanvas
  send(message: ClientInput): boolean
  allows(capability: Capability): boolean
  /** Whether something open over the screen holds its input back. */
  blocked(): boolean
  /** A touch, a key or text went nowhere: the screen is not connected. */
  onUnsent?(): void
  /** Something a person did that this device cannot take, said once. */
  onRefused?(message: string): void
}

/** What a pinch on a device that takes one finger at a time says. */
export const NO_PINCH =
  'This device cannot be pinched from here: it takes one finger at a time. A simulator pinches through SimMirror’s '
  + 'native connector, and an Android device through scrcpy.'

export interface ViewerInput {
  /** Send what was typed but not sent yet. */
  flushTyped(): void
  /** The connection ended: no finger is down any more. */
  releaseFinger(): void
  /** Take the next press on the screen for this, at a share of it, and send nothing of it; null to send presses again. */
  takeNext(take: ((at: readonly [number, number]) => void) | null): void
  destroy(): void
}

export function attachInput({ canvas, screen, send, allows, blocked, onUnsent, onRefused }: InputOptions): ViewerInput {
  /** Send what a person meant as one thing -- a finger down, a key, some text -- and say so when it went nowhere. A
   * move or a lift that went nowhere follows a down that was already said. */
  const deliver = (message: ClientInput) => {
    if (!send(message)) onUnsent?.()
  }
  /** The pointer a touch is following; one finger at a time. */
  let finger: number | null = null
  /** Where that finger is. */
  let where = { nx: 0, ny: 0 }
  /** Two fingers on a touch screen, by their pointers: they pinch. */
  let pair: Map<number, At> | null = null
  let move: { nx: number; ny: number } | null = null
  /** A macOS app's wheel, waiting to be sent. */
  let wheel: { nx: number; ny: number; dy: number; dx: number } | null = null
  let hover: { nx: number; ny: number } | null = null
  let pending: number | null = null
  /** When the last move or scroll went. */
  let sentAt = Number.NEGATIVE_INFINITY
  let typed = ''
  let typeTimer: number | null = null

  function flushPointer(): void {
    if (pending !== null) window.clearTimeout(pending)
    pending = null
    sentAt = performance.now()
    if (move && finger !== null) send({ type: 'touch', phase: 'move', ...move })
    move = null
    if (wheel) send({ type: 'wheel', ...wheel })
    wheel = null
    if (hover) send({ type: 'pointer', action: 'hover', ...hover })
    hover = null
  }

  /** Send what waits at once when `MOVE_MS` has passed since the last send, else once it has -- on a timer, not a
   * paint: a page whose window is hidden does not paint, and its moves must still go. */
  function schedule(): void {
    const wait = sentAt + MOVE_MS - performance.now()
    if (wait <= 0) flushPointer()
    else pending ??= window.setTimeout(flushPointer, wait)
  }

  function flushTyped(): void {
    if (typeTimer !== null) window.clearTimeout(typeTimer)
    typeTimer = null
    if (typed) deliver({ type: 'text', text: typed })
    typed = ''
  }

  const touchWheel = createWheelTouch({
    area: () => screen.area(),
    points: () => screen.size(),
    send,
    moveMs: MOVE_MS,
    onUnsent,
  })
  const pinch = createPinchTouch({
    area: () => screen.area(),
    points: () => screen.size(),
    send,
    can: () => allows('input_multitouch'),
    moveMs: MOVE_MS,
    onUnsent,
    onRefused: () => onRefused?.(NO_PINCH),
  })
  /** Who takes the next press in place of the device. */
  let taker: ((at: readonly [number, number]) => void) | null = null
  /** Whether Safari's gesture events are saying the pinch under way: a wheel then says nothing more of it. */
  let gesturing = false

  const spanOf = (two: Map<number, At>) => [...two.values()] as unknown as Two

  /** A second finger on a touch screen: the first was never a press of its own, and the two pinch from where they are. */
  function second(event: PointerEvent, at: At): void {
    event.preventDefault()
    if (!allows('input_multitouch')) return void onRefused?.(NO_PINCH)
    if (typeof canvas.setPointerCapture === 'function') canvas.setPointerCapture(event.pointerId)
    if (move) flushPointer()
    pair = new Map([[finger!, where], [event.pointerId, at]])
    finger = null
    send({ type: 'touch', phase: 'cancel', ...where })
    pinch.put(spanOf(pair))
  }

  function takeNext(take: typeof taker): void {
    taker = take
    canvas.toggleAttribute('data-picking', take !== null)
  }

  canvas.addEventListener('pointerdown', (event) => {
    if (taker && !blocked()) {
      const at = screen.point(event)
      event.preventDefault()
      if (!at.inside || event.button !== 0) return
      const take = taker
      takeNext(null)
      return take([share(at.nx), share(at.ny)])
    }
    if (event.button === 2 && !blocked() && allows('input_pointer')) {
      const at = screen.point(event)
      if (at.inside) deliver({ type: 'pointer', action: 'secondary', nx: share(at.nx), ny: share(at.ny) })
      event.preventDefault()
      return
    }
    if (pair || event.button !== 0 || blocked() || !allows('input_touch')) return
    const at = screen.point(event)
    if (!at.inside) return
    if (finger !== null) {
      if (event.pointerType === 'touch') second(event, at)
      return
    }
    event.preventDefault()
    // Fingers the wheel or a pinch put down lift first: one gesture at a time.
    touchWheel.lift()
    pinch.lift()
    finger = event.pointerId
    if (typeof canvas.setPointerCapture === 'function') canvas.setPointerCapture(event.pointerId)
    canvas.focus()
    where = { nx: share(at.nx), ny: share(at.ny) }
    deliver({ type: 'touch', phase: 'down', ...where })
  })
  canvas.addEventListener('pointermove', (event) => {
    if (pair?.has(event.pointerId)) {
      pair.set(event.pointerId, screen.point(event))
      pinch.spread(spanOf(pair))
      return
    }
    if (finger === null && !blocked() && allows('input_pointer')) {
      const at = screen.point(event)
      if (at.inside) { hover = { nx: share(at.nx), ny: share(at.ny) }; schedule() }
      return
    }
    if (event.pointerId !== finger) return
    const at = screen.point(event)
    move = where = { nx: share(at.nx), ny: share(at.ny) }
    schedule()
  })
  const lift = (phase: 'up' | 'cancel') => (event: PointerEvent) => {
    if (pair?.has(event.pointerId)) {
      // One of two lifts: the pinch is over, and the other is no finger of its own.
      pair = null
      pinch.end()
      return
    }
    if (event.pointerId !== finger) return
    // A move still waiting is where the finger went before it lifted: it goes first.
    if (move) flushPointer()
    const at = screen.point(event)
    finger = null
    send({ type: 'touch', phase, nx: share(at.nx), ny: share(at.ny) })
  }
  canvas.addEventListener('pointerup', lift('up'))
  canvas.addEventListener('pointercancel', lift('cancel'))
  canvas.addEventListener('wheel', (event) => {
    const at = screen.point(event)
    if (blocked()) {
      touchWheel.lift()
      pinch.lift()
      return
    }
    if (event.ctrlKey) {
      // A pinch: never a zoom of the page over the screen, and two fingers on a device that takes them.
      if (at.inside || pinch.active) event.preventDefault()
      if (gesturing || pair || finger !== null || !allows('input_touch') || allows('input_pointer')) return
      touchWheel.lift()
      pinch.wheel(event, at)
      return
    }
    if (pinch.active) {
      // A scroll while fingers pinch is part of the pinch, not a finger of its own.
      if (at.inside) event.preventDefault()
      return
    }
    if (allows('input_pointer')) {
      if (!at.inside) return
      event.preventDefault()
      wheel = { nx: share(at.nx), ny: share(at.ny), dy: (wheel?.dy ?? 0) + event.deltaY, dx: (wheel?.dx ?? 0) + event.deltaX }
      schedule()
      return
    }
    if (!allows('input_touch')) return
    if (finger !== null) {
      // A finger already dragging holds the screen; the page does not scroll under it either.
      if (at.inside) event.preventDefault()
      return
    }
    if (touchWheel.wheel(event, at)) event.preventDefault()
  }, { passive: false })
  // Safari's pinch: the same, as gestures rather than a wheel, with the scale since it began.
  type Gesture = Event & { clientX?: number; clientY?: number; scale?: number }
  const over = (event: Gesture) =>
    event.clientX === undefined ? null : screen.point({ clientX: event.clientX, clientY: event.clientY ?? 0 })
  canvas.addEventListener('gesturestart', (event: Gesture) => {
    const at = over(event)
    if (at !== null && !at.inside) return
    event.preventDefault()
    if (at === null || blocked() || pair || finger !== null || !allows('input_touch') || allows('input_pointer')) return
    touchWheel.lift()
    gesturing = true
    pinch.start(at)
  })
  canvas.addEventListener('gesturechange', (event: Gesture) => {
    const at = over(event)
    if (gesturing || at === null || at.inside) event.preventDefault()
    if (gesturing && event.scale !== undefined) pinch.scale(event.scale)
  })
  canvas.addEventListener('gestureend', (event: Gesture) => {
    if (!gesturing) return
    event.preventDefault()
    gesturing = false
    pinch.end()
  })
  canvas.addEventListener('contextmenu', (event) => event.preventDefault())
  canvas.addEventListener('keydown', (event) => {
    // The device gets the keys; the page's own shortcuts do not see them.
    event.stopPropagation()
    if (!blocked() && allows('input_pointer') && (event.metaKey || event.ctrlKey || event.altKey || /^F\d+$/.test(event.key))) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'v') return
      event.preventDefault()
      flushTyped()
      const modifiers = [event.metaKey ? 'cmd' : '', event.ctrlKey ? 'ctrl' : '', event.altKey ? 'alt' : '', event.shiftKey ? 'shift' : ''].filter(Boolean)
      deliver({ type: 'chord', chord: [...modifiers, KEY_MAP[event.key] ?? event.key.toLowerCase()].join('+') })
      return
    }
    if (event.metaKey || event.ctrlKey || blocked()) return
    const name = KEY_MAP[event.key]
    if (name) {
      if (!allows('input_key')) return
      event.preventDefault()
      flushTyped()
      deliver({ type: 'key', name })
    } else if (event.key.length === 1 && allows('input_text')) {
      event.preventDefault()
      typed += event.key
      if (typed.length >= TEXT_MAX_CHARS) flushTyped()
      else if (typeTimer === null) typeTimer = window.setTimeout(flushTyped, TYPE_SETTLE_MS)
    }
  })
  canvas.addEventListener('paste', (event) => {
    const text = event.clipboardData?.getData('text/plain')
    if (!text || blocked() || !allows('input_text')) return
    event.preventDefault()
    flushTyped()
    deliver({ type: 'text', text: text.slice(0, TEXT_MAX_CHARS) })
  })

  return {
    flushTyped,
    takeNext,
    releaseFinger() {
      finger = null
      pair = null
      gesturing = false
      touchWheel.release()
      pinch.release()
    },
    destroy() {
      touchWheel.destroy()
      pinch.destroy()
      if (typeTimer !== null) window.clearTimeout(typeTimer)
      if (pending !== null) window.clearTimeout(pending)
    },
  }
}
