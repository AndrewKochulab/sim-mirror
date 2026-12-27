// SPDX-License-Identifier: Apache-2.0
/**
 * *Groceries*, a small app that is only a drawing: what stands on the screen of a stand-in device, painted with a
 * canvas's own lines and letters. The viewer gets it as it gets a real screen, as pictures.
 */

export type Page = 'lists' | 'list' | 'home' | 'lock' | 'recents' | 'shops'
export type Shell = 'iphone' | 'ipad' | 'android' | 'mac'

/** What the drawn device shows. */
export interface Scene {
  shell: Shell
  page: Page
  dark: boolean
  /** How large its letters are; 1 is usual. */
  letters: number
  /** A status bar for a demo: 9:41, everything full. */
  demo: boolean
  /** Something over the page. */
  over: 'ask' | 'menu' | 'keyboard' | 'paste' | null
  /** What has been typed into the field. */
  typed: string
  /** How far the list is scrolled, and how near the map is. */
  scrolled: number
  zoom: number
  /** The volume being changed, from 0 to 1. */
  volume: number | null
  rows: readonly string[]
}

export const SCENE: Scene = {
  shell: 'iphone', page: 'lists', dark: false, letters: 1, demo: false, over: null, typed: '', scrolled: 0, zoom: 1,
  volume: null, rows: ['Oat milk', 'Tomatoes', 'Coffee', 'Bread'],
}

const LISTS: ReadonlyArray<[name: string, count: string]> = [
  ['Weekend', '4 things'], ['Party', '2 things'], ['Baking', '2 things'], ['Shops near me', 'On a map'],
]
const APPS: ReadonlyArray<[name: string, color: string]> = [
  ['Groceries', '#0f7a6c'], ['Notes', '#c99a2e'], ['Maps', '#3a7fc4'], ['Photos', '#b05c97'], ['Mail', '#4d6bd6'],
  ['Clock', '#20262b'], ['Settings', '#7d868d'], ['Music', '#c4513f'],
]
const KEYS = ['qwertyuiop', 'asdfghjkl', 'zxcvbnm']
const FONT = '-apple-system, "Helvetica Neue", Arial, sans-serif'

interface Inks {
  ground: string
  words: string
  quiet: string
  line: string
  card: string
  main: string
  onMain: string
}

const inks = (dark: boolean): Inks => dark
  ? { ground: '#0f1211', words: '#eef3f1', quiet: '#97a4a0', line: '#2a3230', card: '#1b201f', main: '#47c4b0', onMain: '#06130f' }
  : { ground: '#f6f7f6', words: '#18211f', quiet: '#64726e', line: '#dfe5e3', card: '#ffffff', main: '#0f7a6c', onMain: '#ffffff' }

/** Paint the scene, `w` by `h` of the device's points. */
export function paint(ctx: CanvasRenderingContext2D, scene: Scene, w: number, h: number): void {
  const ink = inks(scene.dark)
  const wide = w > h
  const side = scene.shell === 'ipad' || scene.shell === 'mac' ? 34 : wide ? 62 : 20
  const top = scene.shell === 'mac' ? 58 : wide ? 24 : scene.shell === 'iphone' ? 68 : 50
  const size = (px: number) => px * scene.letters

  const say = (text: string, x: number, y: number, px: number, color: string, weight = 400) => {
    ctx.font = `${weight} ${px}px ${FONT}`
    ctx.fillStyle = color
    ctx.fillText(text, x, y)
  }
  const middle = (text: string, x: number, y: number, px: number, color: string, weight = 400) => {
    ctx.textAlign = 'center'
    say(text, x, y, px, color, weight)
    ctx.textAlign = 'start'
  }
  const box = (x: number, y: number, bw: number, bh: number, r: number, color: string) => {
    ctx.beginPath()
    ctx.roundRect(x, y, bw, bh, r)
    ctx.fillStyle = color
    ctx.fill()
  }

  function lists(): void {
    title('Lists')
    let y = top + size(66)
    for (const [name, count] of LISTS) {
      say(name, side, y + size(22), size(17), ink.words, 500)
      say(count, side, y + size(42), size(13), ink.quiet)
      box(side, y + size(56), w - 2 * side, 1, 0, ink.line)
      y += size(57)
    }
    const at = Math.min(y + 18, h - 92)
    box(side, at, w - 2 * side, 48, 13, ink.main)
    middle('New list', w / 2, at + 30, 16, ink.onMain, 600)
  }

  function title(text: string, back = ''): void {
    if (back) say(`‹ ${back}`, side - 4, top + size(14), size(16), ink.main)
    say(text, side, top + size(back ? 50 : 30), size(29), ink.words, 700)
  }

  function list(): void {
    title('Weekend', 'Lists')
    ctx.save()
    ctx.beginPath()
    ctx.rect(0, top + size(64), w, h)
    ctx.clip()
    let y = top + size(66) - scene.scrolled
    scene.rows.forEach((name, index) => {
      const bought = index === 0
      ctx.beginPath()
      ctx.arc(side + size(11), y + size(24), size(11), 0, 2 * Math.PI)
      ctx.lineWidth = 1.5
      ctx.strokeStyle = bought ? ink.main : ink.quiet
      if (bought) ctx.fillStyle = ink.main
      if (bought) ctx.fill()
      ctx.stroke()
      say(name, side + size(34), y + size(30), size(17), bought ? ink.quiet : ink.words, 500)
      box(side, y + size(48), w - 2 * side, 1, 0, ink.line)
      y += size(49)
    })
    ctx.restore()
    const at = h - (scene.over === 'keyboard' ? 286 : wide ? 70 : 88)
    box(0, at - 10, w, h, 0, ink.ground)
    box(side, at, w - 2 * side - 84, 46, 13, scene.dark ? '#1f2523' : '#e9ecea')
    say(scene.typed || 'Add something', side + 14, at + 29, 16, scene.typed ? ink.words : ink.quiet)
    box(w - side - 76, at, 76, 46, 13, ink.main)
    middle('Add', w - side - 38, at + 29, 16, ink.onMain, 600)
  }

  function shops(): void {
    title('Shops near me', 'Lists')
    const y = top + size(70)
    ctx.save()
    ctx.beginPath()
    ctx.roundRect(side, y, w - 2 * side, 190, 16)
    ctx.clip()
    box(side, y, w - 2 * side, 190, 0, scene.dark ? '#20262a' : '#e8ece4')
    ctx.translate(w / 2, y + 95)
    ctx.scale(scene.zoom, scene.zoom)
    ctx.strokeStyle = scene.dark ? '#3a434a' : '#ffffff'
    ctx.lineWidth = 8
    for (const [x1, y1, x2, y2] of [[-300, -40, 300, -10], [-300, 50, 300, 30], [-90, -200, -60, 200], [70, -200, 90, 200]]) {
      ctx.beginPath()
      ctx.moveTo(x1, y1)
      ctx.lineTo(x2, y2)
      ctx.stroke()
    }
    ctx.beginPath()
    ctx.arc(0, 0, 8, 0, 2 * Math.PI)
    ctx.fillStyle = '#2f7be0'
    ctx.fill()
    ctx.restore()
    let at = y + 206
    for (const [name, far] of [['Corner shop', '200 m'], ['Market hall', '650 m']]) {
      say(name, side, at + size(20), size(17), ink.words, 500)
      say(far, side, at + size(38), size(13), ink.quiet)
      at += size(52)
    }
  }

  function home(): void {
    const sky = ctx.createLinearGradient(0, 0, w, h)
    sky.addColorStop(0, scene.dark ? '#24425a' : '#7fb7d8')
    sky.addColorStop(1, scene.dark ? '#5b3826' : '#e3a37a')
    ctx.fillStyle = sky
    ctx.fillRect(0, 0, w, h)
    const across = wide ? 8 : 4
    const step = (w - 2 * side) / across
    APPS.forEach(([name, color], index) => {
      const x = side + step * (index % across) + step / 2
      const y = top + 30 + Math.floor(index / across) * 96
      box(x - 29, y, 58, 58, 15, color)
      middle(name[0], x, y + 40, 28, '#ffffff', 600)
      middle(name, x, y + 75, 12, '#ffffff')
    })
  }

  function lock(): void {
    ctx.fillStyle = '#16242f'
    ctx.fillRect(0, 0, w, h)
    middle('Saturday 14 March', w / 2, top + 46, 18, '#ffffff', 500)
    middle(scene.demo ? '9:41' : '14:22', w / 2, top + 128, 84, '#ffffff', 600)
  }

  function recents(): void {
    box(0, 0, w, h, 0, scene.dark ? '#26302d' : '#d8dedb')
    const each = (w - 3 * 22) / 2
    for (const [index, name] of ['Groceries', 'Settings'].entries()) {
      const x = 22 + index * (each + 22)
      box(x, h * 0.14, each, h * 0.66, 22, ink.card)
      say(name, x + 16, h * 0.14 + 34, 15, ink.words, 600)
      for (let line = 0; line < 5; line++) box(x + 16, h * 0.14 + 58 + line * 24, each - 32, 12, 4, ink.line)
    }
  }

  function ask(): void {
    if (scene.over === 'paste') return question(['“Groceries” would like to', 'paste from Mac'], 'Do you want to allow this?', ['Don’t allow', 'Allow paste'])
    question(['Allow “Groceries” to use', 'your location?'], 'It shows the shops near you.', ['Don’t allow', 'Allow once'])
  }

  function question(title: readonly [string, string], why: string, answers: readonly [string, string]): void {
    box(0, 0, w, h, 0, 'rgba(0, 0, 0, .32)')
    const bw = Math.min(330, w - 36)
    const x = (w - bw) / 2
    const y = (h - 214) / 2
    box(x, y, bw, 214, 26, ink.card)
    middle(title[0], w / 2, y + 40, 17, ink.words, 650)
    middle(title[1], w / 2, y + 62, 17, ink.words, 650)
    middle(why, w / 2, y + 90, 14, ink.quiet)
    box(x + 16, y + 150, bw / 2 - 21, 46, 13, scene.dark ? '#2a3230' : '#e9ecea')
    middle(answers[0], x + 16 + (bw / 2 - 21) / 2, y + 179, 15, ink.words)
    box(x + bw / 2 + 5, y + 150, bw / 2 - 21, 46, 13, ink.main)
    middle(answers[1], x + bw / 2 + 5 + (bw / 2 - 21) / 2, y + 179, 15, ink.onMain, 600)
  }

  function menu(): void {
    box(0, 0, w, h, 0, 'rgba(0, 0, 0, .18)')
    const y = top + size(66) + size(49) * 2 + 8
    box(side, y, 210, 138, 16, ink.card)
    for (const [index, name] of ['Rename', 'Move to a list', 'Remove'].entries()) {
      say(name, side + 18, y + 30 + index * 46, 16, name === 'Remove' ? '#d2473b' : ink.words)
      if (index) box(side, y + index * 46, 210, 1, 0, ink.line)
    }
  }

  function keyboard(): void {
    const high = 226
    box(0, h - high, w, high, 0, scene.dark ? '#2a2d31' : '#d3d7dc')
    const key = Math.min(34, (w - 60) / 10)
    KEYS.forEach((row, line) => {
      const start = (w - row.length * (key + 5) + 5) / 2
      for (const [index, letter] of [...row].entries()) {
        const x = start + index * (key + 5)
        box(x, h - high + 12 + line * 50, key, 41, 6, scene.dark ? '#5b6066' : '#ffffff')
        middle(letter, x + key / 2, h - high + 39 + line * 50, 19, scene.dark ? '#ffffff' : '#111111')
      }
    })
    box(w / 2 - 92, h - high + 162, 184, 41, 6, scene.dark ? '#5b6066' : '#ffffff')
    middle('space', w / 2, h - high + 188, 15, scene.dark ? '#ffffff' : '#111111')
  }

  /** What the device itself draws round every page: the time, the battery, the camera, the line at the bottom. */
  function shell(): void {
    const color = scene.page === 'home' || scene.page === 'lock' ? '#ffffff' : ink.words
    if (scene.shell === 'mac') {
      box(0, 0, w, 40, 0, scene.dark ? '#1a1f1d' : '#eaedeb')
      for (const [index, dot] of ['#ff5f57', '#febc2e', '#28c840'].entries()) box(14 + index * 20, 14, 12, 12, 6, dot)
      say('Groceries', 84, 25, 13, ink.words, 600)
      return
    }
    if (!wide) {
      const y = scene.shell === 'iphone' ? 38 : 28
      const inset = scene.shell === 'iphone' ? 42 : 22
      say(scene.demo ? '9:41' : '14:22', inset, y, scene.shell === 'iphone' ? 16 : 13, color, 600)
      ctx.strokeStyle = color
      ctx.lineWidth = 1
      ctx.strokeRect(w - inset - 25, y - 11, 24, 11)
      box(w - inset - 23, y - 9, scene.demo ? 20 : 11, 7, 1.5, color)
    }
    if (scene.shell === 'iphone') {
      if (wide) box(12, h / 2 - 58, 34, 116, 17, '#050606')
      else box(w / 2 - 58, 13, 116, 34, 17, '#050606')
    }
    if (scene.shell === 'android') box(w / 2 - 8, 14, 16, 16, 8, '#050606')
    const bar = scene.shell === 'android' ? 96 : 136
    if (scene.page !== 'recents') box((w - bar) / 2, h - 13, bar, 5, 3, color)
  }

  ctx.textAlign = 'start'
  box(0, 0, w, h, 0, ink.ground)
  const pages: Record<Page, () => void> = { lists, list, home, lock, recents, shops }
  pages[scene.page]()
  if (scene.over === 'ask' || scene.over === 'paste') ask()
  if (scene.over === 'menu') menu()
  if (scene.over === 'keyboard') keyboard()
  shell()
  if (scene.volume !== null) {
    box(w - 26, h * 0.24, 9, 150, 5, 'rgba(0, 0, 0, .3)')
    box(w - 26, h * 0.24 + 150 * (1 - scene.volume), 9, 150 * scene.volume, 5, scene.dark ? '#ffffff' : '#18211f')
  }
}

/** What a button of the device does to its screen, as far as a drawing goes. */
export function pressed(scene: Scene, button: string): Scene {
  if (button === 'home') return { ...scene, page: 'home', over: null }
  if (button === 'lock') return { ...scene, page: scene.page === 'lock' ? 'lists' : 'lock', over: null }
  if (button === 'app_switch') return { ...scene, page: scene.page === 'recents' ? 'lists' : 'recents', over: null }
  if (button === 'back') return { ...scene, page: scene.page === 'list' || scene.page === 'shops' ? 'lists' : 'home', over: null }
  if (button === 'volume_up' || button === 'volume_down') {
    const by = button === 'volume_up' ? 0.1 : -0.1
    return { ...scene, volume: Math.max(0, Math.min(1, (scene.volume ?? 0.6) + by)) }
  }
  return scene
}
