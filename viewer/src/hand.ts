// SPDX-License-Identifier: Apache-2.0
/**
 * What a person's hand does on the screen, drawn where it does it: a ring where it pressed, a trail where it swept up or
 * down, two rings where two fingers pinched. It is drawn from what is sent to the device, so nothing is shown that did
 * not go there, and it says nothing the device's own screen does not show a moment later.
 */
import type { ClientInput } from './protocol.generated'

/** How far a finger goes, as a share of the screen, before it was a swipe and not a press. */
const SWEPT = 0.06
/** Taken away after this where nothing animates it. */
const GONE_MS = 900

interface Point {
  nx: number
  ny: number
}

export interface Hand {
  sent(message: ClientInput): void
  destroy(): void
}

const between = (a: Point, b: Point) => Math.hypot(a.nx - b.nx, a.ny - b.ny)
const share = (value: number) => `${(value * 100).toFixed(2)}%`

/** `over` lies exactly over the device's screen. */
export function createHand(over: HTMLElement): Hand {
  let began: Point | null = null
  let last: Point | null = null
  let pinch: { fingers: Point[]; spread: number } | null = null
  const timers = new Set<number>()

  function draw(kind: 'ring' | 'trail' | 'finger', style: Record<string, string>): void {
    const mark = document.createElement('i')
    mark.className = `smv-hand smv-hand-${kind}`
    for (const [name, value] of Object.entries(style)) mark.style.setProperty(name, value)
    over.append(mark)
    if (typeof mark.getAnimations === 'function' && mark.getAnimations().length) {
      mark.addEventListener('animationend', () => mark.remove())
      return
    }
    const timer = window.setTimeout(() => {
      timers.delete(timer)
      mark.remove()
    }, GONE_MS)
    timers.add(timer)
  }

  function lifted(): void {
    if (!began || !last) return
    const down = last.ny - began.ny
    if (between(began, last) < SWEPT) {
      draw('ring', { left: share(last.nx), top: share(last.ny) })
    } else if (Math.abs(down) > Math.abs(last.nx - began.nx)) {
      draw('trail', {
        left: share(began.nx), top: share(Math.min(began.ny, last.ny)), height: share(Math.abs(down)),
        '--smv-hand-turn': down > 0 ? '180deg' : '0deg',
      })
    }
  }

  function parted(): void {
    if (!pinch) return
    const [a, b] = pinch.fingers
    const closer = between(a, b) < pinch.spread
    for (const [at, away] of [[a, b], [b, a]]) {
      draw('finger', {
        left: share(at.nx), top: share(at.ny), '--smv-hand-from': at.nx < away.nx === closer ? '-34px' : '34px',
      })
    }
  }

  return {
    sent(message) {
      if (message.type === 'touch') {
        const point = { nx: message.nx, ny: message.ny }
        if (message.phase === 'down') began = point
        last = point
        if (message.phase === 'up') lifted()
        if (message.phase === 'up' || message.phase === 'cancel') began = last = null
      } else if (message.type === 'multi_touch') {
        const fingers = message.fingers.map(({ nx, ny }) => ({ nx, ny }))
        if (message.phase === 'down') pinch = { fingers, spread: between(fingers[0], fingers[1]) }
        else if (pinch && fingers.length === 2) pinch.fingers = fingers
        if (message.phase === 'up') parted()
        if (message.phase === 'up' || message.phase === 'cancel') pinch = null
      }
    },
    destroy() {
      for (const timer of timers) window.clearTimeout(timer)
      timers.clear()
    },
  }
}
