// SPDX-License-Identifier: Apache-2.0
/** Setting touch up, step by step: what is built or fetched, who signs for it, and how far it is (`touch-setup.ts`). */
import type { DialogContent } from './dialog'
import { escapeHTML } from './escape'
import type { IconRenderer } from './icons'
import type { DeviceKind, TeamSource, TouchSetup } from './protocol.generated'

const FROM: Readonly<Record<TeamSource, string>> = {
  project: 'The team of your project', setting: 'The team in the settings', mac: 'The only team on this Mac',
}
const STEPS = {
  phone: ['Get WebDriverAgent', 'Build it for your phone', 'Put it on the phone', 'Start it'],
  android: ['Get scrcpy', 'Check that it is the right one', 'Start it on the phone'],
} as const

export interface TouchDialogState {
  setup: TouchSetup
  device: { name: string; kind: DeviceKind | null }
  /** It was asked for, and the server has not answered yet. */
  asked: boolean
  icon: IconRenderer
  setUp(): void
}

export function touchDialog({ setup, device, asked, icon, setUp }: TouchDialogState): DialogContent {
  const android = device.kind === 'android'
  const signed = setup.team ? `Signed by team ${setup.team}` : ''
  if (setup.state === 'ready' || setup.state === 'not_needed') {
    return { title: 'It can be touched', help: 'There is nothing to do here.', buttons: [{ label: 'Done', main: true }] }
  }
  if (setup.state === 'needs_team' || setup.state === 'off') {
    return {
      title: setup.state === 'off' ? 'It is switched off' : 'Which team signs for it?', help: setup.message, buttons: [{ label: 'Close' }],
    }
  }
  if (setup.state === 'building' || setup.state === 'starting') {
    const steps = android ? STEPS.android : STEPS.phone
    const at = setup.state === 'starting' ? steps.length - 1 : android ? 0 : 1
    return {
      title: `Getting ${device.name} ready`,
      help: `${android ? 'This takes a moment.' : 'About 2 minutes the first time.'} You can close this, it goes on.`,
      body: `<ol class="smv-steps">${steps.map((step, index) => {
        const how = index < at ? 'done' : index === at ? 'now' : 'later'
        const mark = how === 'done' ? icon('done') : `<i class="${how === 'now' ? 'smv-spin' : 'smv-later'}"></i>`
        return `<li data-how="${how}"${how === 'now' ? ' aria-current="step"' : ''}>${mark}<p><strong>${step}</strong>`
          + `${how === 'now' && signed && !android ? `<span>${escapeHTML(signed)}</span>` : ''}</p></li>`
      }).join('')}</ol>`,
      buttons: [{ label: 'Close' }],
    }
  }
  const failed = setup.state === 'failed'
  const team = setup.team && setup.team_from
    ? `<dl class="smv-signed"><dt>Signed by</dt><dd>${FROM[setup.team_from]}<span>${escapeHTML(setup.team)}</span></dd></dl>` : ''
  const last = failed
    ? `<div class="smv-dialog-note" data-tone="bad">${icon('failed')}<p><strong>It did not start last time</strong><span>${escapeHTML(setup.message)}</span></p></div>`
    : ''
  return {
    title: android ? 'See it live' : 'Set up touch',
    help: android ? 'SimMirror gets scrcpy, checks it, and starts it on the phone. Nothing stays there.'
      : 'Once for each phone. SimMirror builds a small helper, signed by you. It is only reached over the cable, and removed with one command.',
    body: team + last,
    buttons: [{ label: 'Not now' }, { label: asked ? 'One moment' : failed ? 'Try again' : 'Set it up', main: true, off: asked, press: setUp }],
  }
}
