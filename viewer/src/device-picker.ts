// SPDX-License-Identifier: Apache-2.0
/**
 * The list of devices: this Mac's simulators, the iPhones and iPads connected to it, then the Android emulators and
 * phones and the Mac apps, each with what stands in its way and which agents work on it.
 */
import { connectionLabel } from './device-kind'
import type { IconRenderer } from './icons'
import { headMarkup, LINE, rowMarkup, type Row } from './menu'
import type { Device, DeviceChoice } from './protocol.generated'

/** How a device the list has reaches this Mac: a real one by cable or network, an emulator on it. */
function reached(choice: DeviceChoice): string {
  if (choice.kind === 'physical') return connectionLabel(choice.connection)
  if (choice.kind === 'android') return choice.connection ? connectionLabel(choice.connection) : 'emulator'
  return ''
}

function choiceRow(choice: DeviceChoice, current: string | undefined): Row {
  const agents = (choice.agents ?? []).map((agent) => `${agent.title} works on it`)
  // What stands in its way may be that it is not connected: said once.
  const said = new Set([choice.runtime, reached(choice), choice.detail, ...agents])
  return {
    label: choice.name,
    detail: [...said].filter(Boolean).join(', '),
    icon: choice.kind === 'mac' ? 'window' : /\biPad\b|\bTab(let)?\b/.test(choice.name) ? 'tablet' : 'devices',
    checked: choice.udid === current,
    off: choice.usable === false,
    data: { smvUdid: choice.udid },
  }
}

/** What the list is of. */
export const DEVICES = 'Devices on this Mac'

export function pickerMarkup(choices: readonly DeviceChoice[], current: Device | null, icon: IconRenderer): string {
  const groups: Array<[label: string, rows: DeviceChoice[]]> = [
    // An older server says no kind: its choices are simulators.
    ['Simulators', choices.filter((choice) => !['physical', 'android', 'mac'].includes(choice.kind))],
    ['iPhone and iPad', choices.filter((choice) => choice.kind === 'physical')],
    ['Android', choices.filter((choice) => choice.kind === 'android')],
    ['Mac apps', choices.filter((choice) => choice.kind === 'mac')],
  ]
  const again = rowMarkup({ label: 'Look again', icon: 'refresh', data: { smv: 'look-again' } }, icon)
  const listed = groups.filter(([, rows]) => rows.length)
  if (!listed.length) return `<p class="smv-picker-note">No simulators or devices on this Mac.</p>${LINE}${again}`
  return headMarkup(DEVICES)
    + listed.map(([label, rows]) => headMarkup(label)
      + rows.map((choice) => rowMarkup(choiceRow(choice, current?.udid), icon)).join('')).join('')
    + LINE + again
}
