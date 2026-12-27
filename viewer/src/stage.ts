// SPDX-License-Identifier: Apache-2.0
/**
 * The device as it stands on the stage: its frame, as large as the room lets it be and never larger than it is, or -- made
 * bigger by a person -- larger than the room, which then scrolls. The frame is drawn round the screen and covers nothing
 * of it but the corners a real one of its kind has round.
 */
import type { DeviceKind, Size } from './protocol.generated'

/** What a device looks like from outside. An old iPhone's screen has square corners, and its frame says so. */
export type Shape = 'phone' | 'square-phone' | 'tablet' | 'android' | 'mac'

/** How the view is laid out: with room for everything, as a column beside a page, or on a phone's whole screen. */
export type Room = 'wide' | 'narrow' | 'phone'

/** How wide the frame is on each side of the screen, in the device's points. A Mac app's window has none. */
const FRAME = 11
/** What stands round the device: beside it, and above and under it with the bar and the foot. */
const BESIDE: Record<Room, number> = { wide: 70, narrow: 26, phone: 26 }
const ABOVE_AND_UNDER: Record<Room, number> = { wide: 134, narrow: 116, phone: 176 }
const SMALLEST = 0.2
const BIGGER = 1.35

export function shapeOf(device: { kind: DeviceKind | null } | null, points: Size): Shape {
  const short = Math.min(points.w, points.h)
  const long = Math.max(points.w, points.h)
  if (device?.kind === 'mac') return 'mac'
  if (short >= 600) return 'tablet'
  if (device?.kind === 'android') return 'android'
  return long / short < 2 ? 'square-phone' : 'phone'
}

/** How large a device is drawn, against its own points: 1 is as large as it is. */
export function scaleOf(stage: Size, device: Size, room: Room, bigger: boolean): number {
  if (stage.w <= 0 || stage.h <= 0 || device.w <= 0 || device.h <= 0) return 1
  const fits = Math.min(1, (stage.w - BESIDE[room]) / device.w, (stage.h - ABOVE_AND_UNDER[room]) / device.h)
  return Math.max(SMALLEST, fits * (bigger ? BIGGER : 1))
}

/** How large a screen a device has that has not said yet: that of the newest of its kind. */
export function pointsOf(device: { kind: DeviceKind | null; name: string } | null): Size {
  if (device?.kind === 'mac') return { w: 760, h: 500 }
  if (device?.kind === 'android') return { w: 412, h: 915 }
  return /ipad/i.test(device?.name ?? '') ? { w: 834, h: 1210 } : { w: 402, h: 874 }
}

export interface StageOptions {
  stage: HTMLElement
  /** The frame round the screen. */
  frame: HTMLElement
  /** What takes room above the device while it is there. */
  note: HTMLElement
  room(): Room
  /** Told how large the device is drawn, whenever that changes. */
  onScale(scale: number): void
}

export interface Stage {
  /** The device shown, and its screen's shape. */
  show(device: { kind: DeviceKind | null } | null, points: Size): void
  readonly bigger: boolean
  setBigger(on: boolean): void
  fit(): void
  destroy(): void
}

export function createStage({ stage, frame, note, room, onScale }: StageOptions): Stage {
  let device: { kind: DeviceKind | null } | null = null
  let points: Size = { w: 0, h: 0 }
  let bigger = false
  let said = 0

  function fit(): void {
    const shape = shapeOf(device, points)
    const round = shape === 'mac' ? 0 : 2 * FRAME
    const whole = { w: points.w + round, h: points.h + round }
    const noted = note.hidden ? 0 : note.offsetHeight + FRAME
    const scale = scaleOf({ w: stage.clientWidth, h: stage.clientHeight - noted }, whole, room(), bigger)
    frame.dataset.shape = shape
    frame.style.setProperty('--smv-scale', scale.toFixed(4))
    frame.style.width = `${whole.w * scale}px`
    frame.style.height = `${whole.h * scale}px`
    if (scale !== said) onScale(scale)
    said = scale
  }

  const watch = typeof ResizeObserver === 'function' ? new ResizeObserver(fit) : null
  watch?.observe(stage)
  watch?.observe(note)

  return {
    show(next, size) {
      device = next
      points = size
      fit()
    },
    get bigger() {
      return bigger
    },
    setBigger(on) {
      bigger = on
      said = 0
      fit()
    },
    fit,
    destroy: () => watch?.disconnect(),
  }
}
