// SPDX-License-Identifier: Apache-2.0
/**
 * Everything else, behind the dots: what a narrow bar has no room for, what is copied here put into the device, which
 * device the project uses, where the view stands, what the page around it brings, and the two ways to end -- letting the
 * device go, and shutting it down. A row is there only when it can be done.
 */
import { isReal } from './device-kind'
import { BAR_BUTTONS } from './bar'
import type { HostAction } from './host'
import type { Row } from './menu'
import type { Capability, Device, PanelButton } from './protocol.generated'

export interface MoreState {
  device: Device | null
  capabilities: readonly Capability[] | null
  narrow: boolean
  dark: boolean
  /** The device's buttons the bar has no room for. */
  buttons: readonly PanelButton[]
  /** Which menus of the bar are there; a narrow view opens them from here. */
  menus: { display: boolean; where: boolean; settings: boolean }
  /** Turning it, where there is a call for it and the bar has no room. */
  turn: boolean
  /** This page can read what was copied. */
  clipboard: boolean
  /** For a view that can show any of the scope's devices: the one it shows instead of the scope's own, and that own. */
  tab: { pinned: string | null; own: string | null } | null
  /** Where the view would go: out of the page into a window, or back; null where it cannot. */
  place: 'window' | 'dock' | null
  pageHref: string | null
  /** What the page around the view can do. */
  actions: readonly HostAction[]
}

export function moreRows(state: MoreState): Row[][] {
  const { device, narrow, dark, menus, tab } = state
  const ready = device?.state === 'ready'
  const can = (capability: Capability) => ready && (state.capabilities === null || state.capabilities.includes(capability))
  const rows = (...found: Array<Row | false | null>) => found.filter((row): row is Row => Boolean(row))
  const real = isReal(device)
  return [
    rows(
      narrow && can('appearance') && {
        label: dark ? 'Make it light' : 'Make it dark', icon: dark ? 'sun' : 'moon', data: { smv: 'appearance' },
      },
      narrow && ready && menus.display && { label: 'How it looks', icon: 'contrast', data: { smv: 'display' } },
      narrow && ready && menus.where && { label: 'Where it is', icon: 'place', data: { smv: 'where' } },
      ...(ready ? BAR_BUTTONS : []).filter(([button]) => state.buttons.includes(button))
        .map(([button, label]): Row => ({ label, icon: button, data: { smv: button } })),
      state.turn && { label: 'Turn it', icon: 'rotate', data: { smv: 'turn' } },
      state.clipboard && can('input_text') && { label: 'Paste what you copied', icon: 'paste', data: { smv: 'paste' } },
    ),
    rows(
      tab !== null && device !== null && device.udid !== tab.own && {
        label: 'Use for the project', detail: 'Its agents come here too', icon: 'check',
        data: { smv: 'use-for-project', smvDevice: device.udid },
      },
      tab !== null && tab.pinned !== null && {
        label: 'Follow the project', detail: 'Show the device it uses', icon: 'route', data: { smv: 'follow' },
      },
      device !== null && { label: 'Connect it again', icon: 'refresh', data: { smv: 'start' } },
      state.place === 'window' && { label: 'Into a window of its own', icon: 'undock', data: { smv: 'place' } },
      state.place === 'dock' && { label: 'Back beside the page', icon: 'dock', data: { smv: 'place' } },
      state.pageHref !== null && {
        label: 'On a page of its own', icon: 'page', href: state.pageHref, data: { smvPage: '' },
      },
      narrow && menus.settings && { label: 'Settings', icon: 'settings', data: { smv: 'settings' } },
    ),
    state.actions.map(({ id, label, icon }) => ({ label, icon, data: { smv: 'host', smvHost: id } })),
    rows(
      {
        label: 'Let it go', icon: 'close', data: { smv: 'stop' },
        detail: real ? 'It is put back as it was' : device?.kind === 'mac' ? 'The app stays open'
          : 'It keeps running for next time',
      },
      // A real device is never shut down from here: it is only let go.
      !real && device?.kind !== 'mac' && { label: 'Shut it down', icon: 'power', bad: true, data: { smv: 'shutdown' } },
    ),
  ]
}
