// SPDX-License-Identifier: Apache-2.0
/** A look at one film or picture that was kept: it plays, or is shown, and each of its files can be saved. */
import { createDialog, type Dialog, type DialogContent } from '../dialog'
import { escapeHTML } from '../escape'
import type { IconRenderer } from '../icons'
import { elapsed, isPrCopy } from '../kept'
import type { Layers } from '../popover'
import type { Recording, RecordingFile } from '../protocol.generated'
import type { KeptFiles, Offer } from './kept-files'
import { isPicture, kindOf, makerOf, measuresOf, titleOf, whenOf } from './kept-words'

export interface KeptItemOptions {
  root: HTMLElement
  icon: IconRenderer
  layers: Layers
  files: KeptFiles
  /** What the server can do with what is kept. */
  offers(): readonly Offer[]
  now(): number
}

export interface KeptItem {
  open(one: Recording, from: HTMLElement): void
  close(): void
  destroy(): void
}

/** The file to look at: a film before its moving picture, and not the small copy while the whole one is there. */
const shownOf = (one: Recording): RecordingFile | undefined =>
  one.files.find((file) => file.format !== 'gif' && !isPrCopy(one, file)) ?? one.files[0]

const playMarkup = (icon: IconRenderer, one: Recording) => `<div class="smv-film">`
  + `<button type="button" class="smv-icon" data-smv-play title="Play" aria-label="Play">${icon('play')}</button>`
  + `<input type="range" min="0" max="1000" value="0" aria-label="Where in the film" data-smv-seek>`
  + `<b data-smv-played>0:00 of ${elapsed(one.duration_ms)}</b></div>`

export function createKeptItem({ root, icon, layers, files, offers, now }: KeptItemOptions): KeptItem {
  let shown: Recording | null = null
  /** What was read and is shown now, to be let go. */
  let addresses: string[] = []
  let copying = false

  const dialog: Dialog = createDialog({ root, icon, layers, onClose: () => {
    shown = null
    letGo()
  } })
  const { panel } = dialog
  const q = <T extends Element>(selector: string) => panel.querySelector<T>(selector)

  function letGo(): void {
    for (const address of addresses) URL.revokeObjectURL(address)
    addresses = []
  }

  function contentOf(one: Recording): DialogContent {
    const file = shownOf(one)
    const film = file?.format === 'mp4'
    const what = isPicture(one) ? 'eye' : 'video'
    const maker = makerOf(one)
    const small = !isPicture(one) && offers().includes('copy') && film && !one.files.some((each) => isPrCopy(one, each))
    const rows = one.files.map((each, at) => `<li>${icon(what)}<p><strong>${escapeHTML(kindOf(one, each))}</strong>`
      + `<span>${escapeHTML(measuresOf(each))}</span></p><button type="button" class="smv-btn" data-smv-save="${at}"`
      + ` aria-label="Save the ${escapeHTML(kindOf(one, each))}">Save</button></li>`).join('')
    const notes = one.notes.map((line) => `<p class="smv-look-note">${escapeHTML(line)}</p>`).join('')
    return {
      title: titleOf(one),
      help: `${whenOf(one, now())}${maker ? `, ${isPicture(one) ? 'taken' : 'recorded'} by ${maker}` : ''}`,
      wide: true,
      body: (file ? `<div class="smv-look" data-smv-look data-reading>${film ? '<video playsinline muted></video>' : `<img alt="${escapeHTML(titleOf(one))}">`}</div>` : '')
        + (film ? playMarkup(icon, one) : '') + `${notes}<ul class="smv-files">${rows}</ul>`
        + (small ? `<button type="button" class="smv-btn" data-smv-small${copying ? ' disabled' : ''}>${copying ? 'Making a small one' : 'Make a small one for a pull request'}</button>` : ''),
      buttons: [
        ...(offers().includes('delete') ? [{ label: 'Delete', bad: true, press: () => {
          dialog.close()
          void files.delete(one)
        } }] : []),
        isPicture(one) ? { label: 'Copy', main: true, press: () => {
          dialog.close()
          void files.copyPicture(one)
        } } : { label: 'Done', main: true },
      ],
    }
  }

  /** Read the file and show it, unless another is looked at by then. */
  async function read(one: Recording): Promise<void> {
    const file = shownOf(one)
    const at = q<HTMLElement>('[data-smv-look]')
    const player = at?.firstElementChild as HTMLVideoElement | HTMLImageElement | null | undefined
    if (!file || !at || !player) return
    letGo()
    /** Read a file and give its address, or nothing once something else is looked at. */
    const addressOf = async (name: string): Promise<string | null> => {
      const blob = await files.file(name)
      if (!player.isConnected) return null
      const address = URL.createObjectURL(blob)
      addresses.push(address)
      return address
    }
    // Until the film is read, how it begins stands there.
    if (player instanceof HTMLVideoElement && one.small) {
      void addressOf(one.small).then((poster) => { if (poster) player.poster = poster }, () => undefined)
    }
    try {
      const address = await addressOf(file.name)
      if (!address) return
      player.src = address
    } catch (error) {
      if (player.isConnected) at.innerHTML = `<p>${escapeHTML((error as { status?: number }).status === 404 ? 'It is not on the disk any more.' : 'It could not be read.')}</p>`
    }
    at.removeAttribute('data-reading')
    follow(player)
  }

  /** The button, the line and the time say where the film is. */
  function follow(player: HTMLVideoElement | HTMLImageElement): void {
    if (!(player instanceof HTMLVideoElement)) return
    const button = q<HTMLElement>('[data-smv-play]')!
    const seek = q<HTMLInputElement>('[data-smv-seek]')!
    const played = q<HTMLElement>('[data-smv-played]')!
    const whole = () => (Number.isFinite(player.duration) && player.duration > 0 ? player.duration : shown!.duration_ms / 1000)
    const paint = () => {
      const label = player.paused ? 'Play' : 'Pause'
      if (button.title !== label) {
        button.title = label
        button.setAttribute('aria-label', label)
        button.innerHTML = icon(player.paused ? 'play' : 'pause')
      }
      const part = Math.min(1, player.currentTime / whole())
      seek.value = String(Math.round(part * 1000))
      seek.style.setProperty('--at', `${(part * 100).toFixed(1)}%`)
      seek.setAttribute('aria-valuetext', `${elapsed(player.currentTime * 1000)} of ${elapsed(whole() * 1000)}`)
      played.textContent = seek.getAttribute('aria-valuetext')
    }
    for (const event of ['play', 'pause', 'ended', 'timeupdate', 'loadedmetadata']) player.addEventListener(event, () => shown && paint())
    button.onclick = () => void (player.paused ? player.play().catch(() => undefined) : player.pause())
    seek.oninput = () => {
      player.currentTime = Number(seek.value) / 1000 * whole()
      paint()
    }
    paint()
  }

  async function small(one: Recording): Promise<void> {
    copying = true
    dialog.draw(contentOf(one))
    const made = await files.small(one)
    copying = false
    if (shown?.id !== one.id) return
    show(made ?? one)
  }

  function show(one: Recording): void {
    shown = one
    dialog.draw(contentOf(one))
    void read(one)
  }

  panel.addEventListener('click', (event) => {
    const target = (event.target as HTMLElement).closest<HTMLElement>('[data-smv-save], [data-smv-small]')
    if (!target || !shown) return
    if (target.dataset.smvSave !== undefined) void files.save(shown.files[Number(target.dataset.smvSave)])
    else void small(shown)
  })

  return {
    open(one, from) {
      shown = one
      dialog.open(from, contentOf(one))
      void read(one)
    },
    close: () => dialog.close(),
    destroy() {
      letGo()
      dialog.destroy()
    },
  }
}
