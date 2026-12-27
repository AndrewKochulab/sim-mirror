// SPDX-License-Identifier: Apache-2.0
/**
 * The settings: every setting a scope has, in plain words, those most people change first and each other one on the page
 * of its section -- or found by typing. Changes gather over all the pages and are saved together.
 *
 * Everything shown comes from the server's `SettingsView` -- the sections, each setting's words and rule, where its value
 * comes from, when a change takes effect -- so a setting added to SimMirror appears here without the viewer changing, and
 * an older server, which sends no plain words, is shown by its settings' names. A save sends the changed values for this
 * project or every project -- those only the whole daemon has are always for every one -- and the server checks all of a
 * change: it answers either the settings as they now are, or why not, which stands at each setting it names. A change to a
 * sensitive setting comes back asking for the code `sim-mirror settings confirm` shows at the terminal, and is sent again
 * with it.
 *
 * It is a dialog over the view (`popover.ts`): Escape, its cross and a press beside it close it, focus stays in it, and
 * while it is open nothing typed reaches the device. What was changed and not saved is still there when it opens again.
 */
import { counted, element, pressable } from './dom'
import type { IconName, IconRenderer } from './icons'
import { groupsMarkup, headMarkup } from './menu'
import { createPopover, type Layers } from './popover'
import type {
  PendingConfirmation, SettingEntry, SettingsChange, SettingsRefusal, SettingsSection, SettingsTarget, SettingsView,
  SettingValue,
} from './protocol.generated'
import { nameOf, renderField, same, type Choices, type Field } from './settings-fields'
import type { SimMirrorTransport } from './transport'

export type SettingsTransport = Required<Pick<SimMirrorTransport, 'settings' | 'changeSettings'>>

export interface SettingsPanelOptions {
  root: HTMLElement
  toggle: HTMLElement
  panel: HTMLElement
  transport: SettingsTransport
  layers: Layers
  icon: IconRenderer
  /** Say something after the panel closed. */
  tell(message: string): void
}

export interface SettingsPanel {
  readonly isOpen: boolean
  /** Open the panel, reading the settings afresh -- from another button that leads here, which then gets focus back -- or
   * close it. */
  toggle(from?: HTMLElement): Promise<void>
  /** Open the panel at a section -- `real_devices`, say -- or go there when it is open. */
  show(section: string): Promise<void>
  close(): void
  destroy(): void
}

/** The page of the settings most people change. No section is called so: a table's name has no star. */
const COMMON = '*'
/** The mark of each section's page; one a newer server adds has a dot. */
const MARKS: Readonly<Record<string, IconName>> = {
  [COMMON]: 'sliders', '': 'settings', connectors: 'route', device: 'devices', real_devices: 'laptop', android: 'devices',
  mac: 'window', stream: 'eye', agent: 'bot', perception: 'search', build: 'terminal', recording: 'record', server: 'globe',
  security: 'lock',
}
const TARGETS: Readonly<Record<SettingsTarget, string>> = { scope: 'This project', all: 'Every project' }
/** How many rows stand for the settings while nobody knows them yet. */
const ROWS = 8

interface Page {
  id: string
  title: string
  entries: SettingEntry[]
}

/** The view's pages: the settings most people change, then a page for each section that has one of its own. */
function pagesOf(view: SettingsView): Page[] {
  const known = new Set(view.sections.map((section) => section.id))
  // An older server says nothing of a section under another.
  const home = (section: SettingsSection) => (section.under != null && known.has(section.under) ? section.under : section.id)
  const homes = new Map(view.sections.map((section) => [section.id, home(section)]))
  const pages = view.sections.filter((section) => homes.get(section.id) === section.id).map((section): Page => ({
    id: section.id, title: section.said || section.title,
    entries: view.settings.filter((entry) => homes.get(entry.section) === section.id),
  }))
  const common = view.settings.filter((entry) => entry.common != null).sort((one, other) => one.common! - other.common!)
  return common.length ? [{ id: COMMON, title: 'Most used', entries: common }, ...pages] : pages
}

/** A refusal's body, when the server said more than a message. */
function refusalOf(error: unknown): SettingsRefusal | null {
  const body = (error as { body?: unknown }).body
  return body && typeof body === 'object' && Array.isArray((body as SettingsRefusal).errors)
    ? body as SettingsRefusal : null
}

/** What a server that answered said; nothing when it did not answer at all. */
const answered = (error: unknown): string | null =>
  ((error as { status?: number }).status ? (error as Error).message : null) || null

/** A change that waits for the code of the terminal. */
interface Waiting {
  change: SettingsChange
  confirmation: PendingConfirmation
  typed: string
  /** What was wrong with the code before. */
  wrong: string | null
}

let panels = 0

export function createSettingsPanel(options: SettingsPanelOptions): SettingsPanel {
  const { panel, transport, icon, root } = options
  panels += 1
  const uid = `smv-settings-${panels}`
  let view: SettingsView | null = null
  let pages: Page[] = []
  let page = COMMON
  let query = ''
  let target: SettingsTarget = 'scope'
  /** What was changed here and not saved, by path. */
  const edits = new Map<string, SettingValue>()
  const problems = new Map<string, string>()
  let waiting: Waiting | null = null
  let reading: 'now' | 'failed' | null = null
  let failure: string | null = null
  let saving = false
  /** What the foot says until something else happens. */
  let said: { text: string; bad?: boolean } | null = null
  let fields: Field[] = []

  // -- The parts that stay while what is in them changes.
  const box = element('div', 'smv-settings-box')
  const nav = element('nav', 'smv-settings-nav')
  const title = element('strong', '', 'Settings')
  title.id = `${uid}-title`
  const finder = element('label', 'smv-settings-find')
  finder.innerHTML = icon('search')
  const find = element('input')
  find.type = 'text'
  find.placeholder = 'Find'
  find.setAttribute('aria-label', 'Find a setting')
  find.autocomplete = 'off'
  find.spellcheck = false
  finder.append(find)
  const tabs = element('div', 'smv-settings-pages')
  tabs.setAttribute('role', 'tablist')
  tabs.setAttribute('aria-label', 'Settings sections')
  tabs.setAttribute('aria-orientation', 'vertical')
  nav.append(title, finder, tabs)

  const main = element('div', 'smv-settings-main')
  main.id = `${uid}-page`
  main.setAttribute('role', 'tabpanel')
  const head = element('header')
  const heading = element('div')
  const h2 = element('h2')
  h2.id = `${uid}-heading`
  main.setAttribute('aria-labelledby', h2.id)
  const sub = element('p')
  heading.append(h2, sub)
  const cross = pressable('smv-icon')
  cross.title = 'Close the settings'
  cross.setAttribute('aria-label', cross.title)
  cross.innerHTML = icon('close')
  head.append(heading, cross)
  const body = element('div', 'smv-settings-body')
  const codeBox = element('div', 'smv-settings-code')
  const foot = element('footer')
  const status = element('span', 'smv-settings-status')
  status.setAttribute('role', 'status')
  const where = pressable('smv-choice')
  where.setAttribute('aria-haspopup', 'menu')
  where.setAttribute('aria-expanded', 'false')
  const whereSaid = element('b')
  where.append(whereSaid)
  where.insertAdjacentHTML('beforeend', icon('choose'))
  const undo = pressable('smv-btn', 'Undo')
  const save = pressable('smv-btn smv-btn-main', 'Save')
  foot.append(status, element('span', 'smv-spacer'), where, undo, save)
  main.append(head, body, codeBox, foot)
  box.append(nav, main)
  const menu = element('div', 'smv-picker')
  menu.setAttribute('role', 'menu')
  menu.hidden = true
  panel.setAttribute('aria-modal', 'true')
  panel.setAttribute('aria-labelledby', title.id)

  const popover = createPopover({
    root, toggle: options.toggle, panel, layers: options.layers, menu: false, outside: false,
    onClose: () => {
      choices?.close()
      panel.replaceChildren()
      query = ''
      forget()
      said = null
      problems.clear()
      if (edits.size && !saving) options.tell('Closed. Nothing was saved.')
    },
  })

  // -- One menu, for whichever button asks for it.
  let picks: Choices['rows'] = []
  let choices: ReturnType<typeof createPopover> | null = null

  function choose(button: HTMLElement, { title: label, rows }: Choices): void {
    choices?.destroy()
    picks = rows
    menu.setAttribute('aria-label', label)
    menu.innerHTML = headMarkup(label) + groupsMarkup([rows.map((row, index) => ({
      label: row.label, detail: row.detail, checked: row.checked ?? false, data: { pick: String(index) },
    }))], icon)
    choices = createPopover({ root, toggle: button, panel: menu, layers: options.layers, onClose: () => { menu.innerHTML = '' } })
    choices.open()
    choices.focusItem('checked')
  }
  menu.addEventListener('click', (event) => {
    const row = (event.target as HTMLElement).closest<HTMLElement>('[data-pick]')
    if (!row) return
    choices!.close('chosen')
    picks[Number(row.dataset.pick)].pick()
  })

  // -- What is shown.
  const entryOf = (path: string) => view!.settings.find((entry) => entry.path === path)
  const editable = () => view !== null && view.access !== 'read'
  /** The page shown: the one gone to, the one that holds the settings of the section gone to, or the first. */
  const shown = () => pages.find((one) => one.id === page)
    ?? pages.find((one) => one.id !== COMMON && one.entries.some((entry) => entry.section === page)) ?? pages[0]
  const wanted = () => query.trim().toLowerCase()

  /** The settings of the page, or those found. */
  function listed(): SettingEntry[] {
    const words = wanted()
    if (!words) return shown()?.entries ?? []
    const texts = (entry: SettingEntry) => `${nameOf(entry)} ${entry.path} ${entry.said ? entry.hint : entry.doc}`
    return view!.settings.filter((entry) => texts(entry).toLowerCase().includes(words))
  }
  /** Whether everything on the page is the whole daemon's, so that there is nothing to choose. */
  const global = () => {
    const entries = wanted() ? [] : listed()
    return entries.length > 0 && entries.every((entry) => entry.reach === 'global')
  }

  function paintPages(): void {
    const at = wanted() ? null : shown()?.id
    const stop = at ?? shown()?.id
    tabs.replaceChildren(...pages.map((one) => {
      const tab = pressable('')
      tab.setAttribute('role', 'tab')
      tab.dataset.page = one.id
      tab.setAttribute('aria-selected', String(one.id === at))
      tab.setAttribute('aria-controls', main.id)
      tab.tabIndex = one.id === stop ? 0 : -1
      tab.innerHTML = icon(MARKS[one.id] ?? 'dot')
      tab.append(element('span', '', one.title))
      const changes = one.id === COMMON ? 0 : one.entries.filter((entry) => edits.has(entry.path)).length
      if (changes) {
        const count = element('b', '', String(changes))
        count.setAttribute('aria-label', counted(changes, 'change'))
        tab.append(count)
      }
      return tab
    }))
    tabs.toggleAttribute('data-reading', pages.length === 0 && reading === 'now')
    if (pages.length === 0 && reading === 'now') tabs.append(...Array.from({ length: ROWS }, () => element('i')))
  }

  /** What stands in place of the settings: why, and what to do about it. */
  function empty(mark: IconName, heads: string, text: string, does: string, main_: boolean, run: () => void): HTMLElement {
    const el = element('div', 'smv-settings-none')
    el.innerHTML = icon(mark)
    const button = pressable(main_ ? 'smv-btn smv-btn-main' : 'smv-btn', does)
    button.addEventListener('click', run)
    el.append(element('strong', '', heads), element('p', '', text), button)
    return el
  }

  function skeleton(): HTMLElement {
    const el = element('div', 'smv-settings-list')
    for (let i = 0; i < ROWS; i++) {
      const row = element('div', 'smv-setting')
      const words = element('div', 'smv-setting-said')
      words.append(element('strong', '', '\u00a0'), element('i', '', '\u00a0'), element('code', '', '\u00a0'))
      row.append(words, element('span', 'smv-setting-fixed', '\u00a0'))
      el.append(row)
    }
    return el
  }

  function rows(): HTMLElement {
    const el = element('div', 'smv-settings-list')
    fields = listed().map((entry) => {
      const field = renderField(entry, {
        editable: editable(), icon, choose,
        value: edits.has(entry.path) ? edits.get(entry.path)! : entry.value,
        onInput: (value) => edit(entry, value),
        onReset: () => reset(entry),
      })
      field.setError(problems.get(entry.path) ?? null)
      return field
    })
    el.append(...fields.map((field) => field.el))
    return el
  }

  function paintBody(): void {
    const words = wanted()
    fields = []
    const entries = view ? listed() : []
    h2.textContent = words ? `${counted(entries.length, 'setting')} found` : shown()?.title ?? 'Settings'
    sub.textContent = view?.access === 'read' ? view.notice ?? '' : global() ? 'For every project on this Mac.' : ''
    sub.hidden = sub.textContent === '' || reading !== null
    body.toggleAttribute('data-reading', reading === 'now')
    body.setAttribute('aria-busy', String(reading === 'now'))
    body.inert = reading === 'now'
    if (reading === 'failed') {
      body.replaceChildren(empty('off', 'They could not be read', failure ?? 'SimMirror did not answer. Your settings are as they were.',
        'Try again', true, () => void read()))
    } else if (reading === 'now' && !entries.length) {
      body.replaceChildren(skeleton())
    } else if (words && !entries.length) {
      body.replaceChildren(empty('search', 'Nothing is called like this', 'Try another word, or its name in the file.', 'Clear', false,
        () => search('')))
    } else {
      body.replaceChildren(rows())
    }
  }

  function paintFoot(): void {
    const n = edits.size
    foot.hidden = !editable() || reading !== null
    status.textContent = saving ? 'Saving…' : said?.text ?? (n ? counted(n, 'change') : 'No changes')
    status.toggleAttribute('data-bad', !saving && said?.bad === true)
    const every = global()
    whereSaid.textContent = TARGETS[every ? 'all' : target]
    where.setAttribute('aria-label', `Save for: ${whereSaid.textContent}`)
    where.disabled = every || saving
    undo.hidden = n === 0
    undo.disabled = saving
    save.disabled = n === 0 || saving || waiting !== null
    save.setAttribute('aria-busy', String(saving))
  }

  function paintCode(): void {
    codeBox.hidden = waiting === null
    codeBox.replaceChildren()
    if (!waiting) return
    const asked = waiting
    const paths = [...asked.change.set.map((one) => one.path), ...asked.change.unset]
    const several = paths.filter((path) => entryOf(path)?.sensitive).length > 1
    const heads = element('strong', '', several ? 'These need you at the terminal' : 'This one needs you at the terminal')
    const text = element('p', '', 'A web page may not decide alone what runs on your Mac. Run this, and type the code it shows.')
    text.id = `${uid}-code`
    const row = element('div')
    const command = pressable('smv-settings-command')
    command.setAttribute('aria-label', `Copy the command ${asked.confirmation.command}`)
    command.append(element('code', '', asked.confirmation.command))
    command.insertAdjacentHTML('beforeend', icon('copy'))
    command.addEventListener('click', () => void copy(asked.confirmation.command))
    const code = element('input')
    code.type = 'text'
    code.autocomplete = 'one-time-code'
    code.autocapitalize = 'characters'
    code.spellcheck = false
    code.placeholder = 'ABCD-EFGH'
    code.value = asked.typed
    code.setAttribute('aria-label', 'The code')
    code.setAttribute('aria-describedby', text.id)
    code.setAttribute('aria-invalid', String(asked.wrong !== null))
    const confirm = pressable('smv-btn smv-btn-main', 'Confirm')
    const ready = () => { confirm.disabled = saving || code.value.trim() === '' }
    code.addEventListener('input', () => {
      asked.typed = code.value
      ready()
    })
    const send = () => {
      if (!confirm.disabled) void run({ ...asked.change, confirmation: code.value.trim() })
    }
    code.addEventListener('keydown', (event) => { if (event.key === 'Enter') send() })
    confirm.addEventListener('click', send)
    ready()
    row.append(command, code, confirm)
    codeBox.toggleAttribute('data-bad', asked.wrong !== null)
    codeBox.append(heads, text, row)
    if (asked.wrong) {
      const why = element('em', '', asked.wrong)
      why.setAttribute('role', 'alert')
      codeBox.append(why)
    }
  }

  function paint(): void {
    paintPages()
    paintBody()
    paintCode()
    paintFoot()
  }

  async function copy(command: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(command)
      said = { text: 'Copied' }
    } catch {
      said = { text: 'It could not be copied. Select it, or type it.', bad: true }
    }
    paintFoot()
  }

  // -- What a person does.
  function go(id: string): void {
    page = id
    query = ''
    find.value = ''
    paint()
    body.scrollTop = 0
    focusPage()
  }

  function search(words: string): void {
    query = words
    if (find.value !== words) {
      find.value = words
      find.focus()
    }
    paint()
  }

  function edit(entry: SettingEntry, value: SettingValue): void {
    if (same(value, entry.value)) edits.delete(entry.path)
    else edits.set(entry.path, value)
    problems.delete(entry.path)
    said = null
    // The code confirms the change it was asked for and no other.
    if (waiting) {
      forget()
      paintCode()
    }
    paintPages()
    paintFoot()
  }

  function dropEdits(): void {
    edits.clear()
    problems.clear()
    forget()
    said = null
    paint()
    // The button that had focus is gone with what it undid.
    focusPage()
  }

  /** What was changed, as it is sent: a change for each target, since a change is written whole or not at all. */
  function changes(): SettingsChange[] {
    const changed = [...edits.keys()].map(entryOf).filter((entry): entry is SettingEntry => entry !== undefined)
    const own = (entry: SettingEntry) => target === 'scope' && entry.reach !== 'global'
    const sent = (['scope', 'all'] as const).map((whom): SettingsChange => ({
      target: whom,
      set: changed.filter((entry) => own(entry) === (whom === 'scope')).map(({ path }) => ({ path, value: edits.get(path)! })),
      unset: [],
      confirmation: null,
    }))
    return sent.filter((change) => change.set.length > 0)
  }

  // One Save: what of it is sent already, and what is still to be.
  let done: SettingsChange[] = []
  let left: SettingsChange[] = []

  /** Give up a save that waits for its code; what was changed stays, to be saved again. */
  function forget(): void {
    if (waiting) left = []
    waiting = null
  }

  /** Send a change, and what is left of the save after it. */
  async function run(change: SettingsChange): Promise<void> {
    saving = true
    said = null
    problems.clear()
    paintFoot()
    let answer: SettingsView
    try {
      answer = await transport.changeSettings(change)
    } catch (error) {
      saving = false
      // Closed while it was saving: there is nothing left to show why.
      if (popover.isOpen) refuse(change, error)
      return
    }
    saving = false
    waiting = null
    for (const { path, value } of change.set) if (edits.has(path) && same(edits.get(path)!, value)) edits.delete(path)
    done.push(change)
    take(answer)
    const rest = left.shift()
    if (rest) return run(rest)
    said = { text: sentence(done) }
    done = []
    if (!popover.isOpen) return
    paint()
    // What had focus -- Save, a setting's Reset -- was drawn again: keep focus in the panel, or Escape is heard nowhere.
    focusPage()
  }

  /** What was saved, and for whom. */
  function sentence(changes: readonly SettingsChange[]): string {
    const [first] = changes
    if (first.unset.length) return `${nameOf(entryOf(first.unset[0])!)}: as it comes`
    const n = changes.reduce((sum, change) => sum + change.set.length, 0)
    const whom = changes.length > 1 ? '' : `, for ${TARGETS[first.target].toLowerCase()}`
    return `${counted(n, 'change')} saved${whom}`
  }

  function refuse(change: SettingsChange, error: unknown): void {
    done = []
    const refusal = refusalOf(error)
    if (refusal?.confirmation) {
      const before = waiting?.confirmation.tries_left ?? null
      const tries = refusal.confirmation.tries_left ?? null
      const wrong = change.confirmation === null ? null
        // As many tries as before, or more: another code is asked for now, since that one was tried too often or is old.
        : tries !== null && before !== null && tries >= before
          ? 'That code is no longer good. Run the command again for a new one'
          : `That is not the code${tries === null ? '' : `. ${counted(tries, 'more try', 'more tries')}, then it needs a new one`}`
      waiting = { change: { ...change, confirmation: null }, confirmation: refusal.confirmation, typed: change.confirmation ?? '', wrong }
      paint()
      const code = codeBox.querySelector('input')!
      code.focus()
      code.select()
      return
    }
    waiting = null
    left = []
    for (const problem of refusal?.errors ?? []) if (entryOf(problem.path)) problems.set(problem.path, problem.message)
    const [first] = problems.keys()
    const at = pages.find((one) => one.id !== COMMON && one.entries.some((entry) => entry.path === first))
    // What is wrong stands at its setting; anything else is said in the foot.
    if (!at) {
      said = { text: refusal?.detail || (error as Error).message || 'The settings could not be saved.', bad: true }
    } else if (!listed().some((entry) => problems.has(entry.path))) {
      query = ''
      find.value = ''
      page = at.id
    }
    paint()
    fields.find((field) => problems.has(field.entry.path))?.focus()
  }

  function reset(entry: SettingEntry): void {
    forget()
    // Put back where the value came from: this project's table, or the whole file.
    void run({ target: entry.origin.layer === 'scope' ? 'scope' : 'all', set: [], unset: [entry.path], confirmation: null })
  }

  function focusPage(): void {
    const tab = tabs.querySelector<HTMLElement>('[tabindex="0"]')
    if (tab) tab.focus()
    else find.focus()
  }

  // -- Reading.
  function take(answer: SettingsView): void {
    view = answer
    pages = pagesOf(answer)
    for (const [path, value] of edits) {
      const entry = entryOf(path)
      if (!entry || entry.locked !== null || same(entry.value, value)) edits.delete(path)
    }
  }

  let asked = 0
  async function read(): Promise<void> {
    asked += 1
    const mine = asked
    reading = 'now'
    paint()
    focusPage()
    let answer: SettingsView | null = null
    try {
      answer = await transport.settings()
    } catch (error) {
      failure = answered(error)
    }
    // Closed while it was read, or read again since.
    if (!popover.isOpen || mine !== asked) return
    reading = answer ? null : 'failed'
    if (answer) take(answer)
    paint()
    if (wanted()) return
    if (answer) focusPage()
    else body.querySelector('button')!.focus()
  }

  function open(from?: HTMLElement): Promise<void> {
    popover.open(from)
    find.value = ''
    panel.replaceChildren(box, menu)
    return read()
  }

  // -- Listening. The parts live as long as the panel, so nothing is listened to twice.
  tabs.addEventListener('click', (event) => {
    const tab = (event.target as HTMLElement).closest<HTMLElement>('[data-page]')
    if (tab) go(tab.dataset.page!)
  })
  tabs.addEventListener('keydown', (event) => {
    const ids = pages.map((one) => one.id)
    const at = ids.indexOf(shown()?.id ?? '')
    const forward = (at + 1) % ids.length
    const back = (at - 1 + ids.length) % ids.length
    const to: Record<string, number> = {
      ArrowDown: forward, ArrowRight: forward, ArrowUp: back, ArrowLeft: back, Home: 0, End: ids.length - 1,
    }
    if (!(event.key in to) || !ids.length) return
    event.preventDefault()
    go(ids[to[event.key]])
  })
  find.addEventListener('input', () => search(find.value))
  where.addEventListener('click', () => choose(where, {
    title: 'Save for',
    rows: (['scope', 'all'] as const).map((one) => ({
      label: TARGETS[one], detail: one === 'scope' ? view!.scope : 'On this Mac', checked: target === one,
      pick() {
        target = one
        paintFoot()
      },
    })),
  }))
  undo.addEventListener('click', dropEdits)
  const saveAll = () => {
    if (save.disabled) return
    const [first, ...rest] = changes()
    left = rest
    void run(first)
  }
  save.addEventListener('click', saveAll)
  body.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && (event.target as HTMLElement).tagName === 'INPUT') saveAll()
  })
  cross.addEventListener('click', () => popover.close('chosen'))
  panel.addEventListener('click', (event) => { if (event.target === panel) popover.close('chosen') })
  panel.addEventListener('keydown', (event) => {
    if (event.key !== 'Tab' || choices?.isOpen) return
    const stops = [...box.querySelectorAll<HTMLElement>('button, input, textarea')]
      .filter((one) => one.tabIndex >= 0 && !(one as HTMLButtonElement).disabled && !one.closest('[hidden], [inert]'))
    const end = event.shiftKey ? stops[0] : stops[stops.length - 1]
    if (event.target !== end) return
    // Focus stays in the dialog.
    event.preventDefault()
    ;(event.shiftKey ? stops[stops.length - 1] : stops[0]).focus()
  })

  return {
    get isOpen() {
      return popover.isOpen
    },
    toggle: (from) => (popover.isOpen ? Promise.resolve(popover.close('toggle')) : open(from)),
    show(section) {
      if (!popover.isOpen) {
        page = section
        return open()
      }
      if (view?.sections.some((known) => known.id === section)) go(section)
      return Promise.resolve()
    },
    close: () => popover.close('api'),
    destroy() {
      choices?.destroy()
      popover.destroy()
    },
  }
}
