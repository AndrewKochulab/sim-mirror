// SPDX-License-Identifier: Apache-2.0
/**
 * A state of the viewer: what its server says, what the device shows, and what a person pressed to get there.
 *
 * A group of them is one file in `groups/`, found by itself: a new part of the viewer brings its states in a file of its
 * own, and changes none that is there.
 */
import type { Capability, ClientInput, DeviceChoice, Encoding, ReasonAbout, ReasonCode } from '../src/protocol.generated'
import type { Standing } from '../src/status-view'
import type { SimMirrorTransport } from '../src/transport'
import type { Placement } from '../src/viewer'
import type { Scene } from './groceries'

/** How much room the view has, and what presses it: a window, a narrow column beside a page, a finger. */
export const FORMS = ['wide', 'narrow', 'touch'] as const
export type Form = (typeof FORMS)[number]
export const LOOKS = ['dark', 'light'] as const
export type Look = (typeof LOOKS)[number]

export const SIZES: Readonly<Record<Form, { w: number; h: number; placement: Placement }>> = {
  wide: { w: 1280, h: 800, placement: 'page' },
  narrow: { w: 460, h: 800, placement: 'dock' },
  touch: { w: 390, h: 844, placement: 'page' },
}

export interface State {
  /** Its address, and what a test calls it: `ready`. */
  id: string
  title: string
  /** What differs from an iPhone's simulator that is ready. */
  device?: Partial<Standing>
  /** What the drawn screen shows; the app's lists when it does not say. */
  scene?: Partial<Scene>
  capabilities?: readonly Capability[]
  connector?: string
  devices?: readonly DeviceChoice[]
  /** The scope's own device, when it is not the one shown. */
  own?: string
  /** The device the view is for, by UDID, when it does not follow the scope's own. */
  pinned?: string
  /** What the server says after the device: an agent's step, input refused. */
  says?: readonly object[]
  /** The start is refused: with these words, for one of the known reasons, or as something else than the server answers. */
  refused?: string | Error | { code: ReasonCode; about?: Partial<ReasonAbout> }
  /** Why the connector is not the one asked for. */
  fallback?: { reason: string; code: ReasonCode | null }
  /** What the server can send, when not only pictures. */
  encodings?: readonly Encoding[]
  /** The page is SimMirror's own, opened from a terminal. */
  terminal?: boolean
  /** Nobody looks at it any more. */
  left?: boolean
  /** Calls that answer otherwise -- or, `undefined`, are not there; made anew for each drawing where they count. */
  transport?: Partial<SimMirrorTransport> | (() => Partial<SimMirrorTransport>)
  /** What is pressed, one after another, by what each button is called; where the forms call it differently, all its
   * names. A button that has no room is looked for behind the dots. Or what is typed into a field, by its name. */
  press?: ReadonlyArray<string | readonly string[] | { into: string; type: string }>
  /** What a hand did on the screen just now, whose mark still stands there. */
  hand?: readonly ClientInput[]
  /** The forms it is for, when not all. */
  only?: readonly Form[]
}

export interface Group {
  title: string
  /** Its place in the list. */
  order: number
  states: readonly State[]
}

/** Every group, in the order of the list. */
export const GROUPS: readonly Group[] = Object.values(
  import.meta.glob<Group>('./groups/*.ts', { eager: true, import: 'default' }),
).sort((a, b) => a.order - b.order)

export const STATES: readonly State[] = GROUPS.flatMap((group) => group.states)

export const stateOf = (id: string | null): State | undefined => STATES.find((state) => state.id === id)
