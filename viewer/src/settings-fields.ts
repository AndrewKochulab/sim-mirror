// SPDX-License-Identifier: Apache-2.0
/**
 * One setting as a row: what it is in plain words, what helps to choose, its name in config.toml small under both, and at
 * the end of the row a control for its rule's kind. A change that is not saved yet, or a value config.toml holds, has a dot;
 * the second can be put back. A setting something above config.toml sets, and every one while the settings may only be
 * read, shows its value in place of the control.
 *
 * A row is built from the server's `SettingEntry` alone, with elements and text rather than markup, so nothing a setting
 * says is ever read as HTML. An older server sends no plain words: its settings go by their names, with what they do under
 * them. Whether a value is allowed is the server's to say (`setError`): the controls only keep a person within what the
 * rule plainly allows, such as a number's bounds.
 */
import { element, pressable } from './dom'
import type { IconRenderer } from './icons'
import type { SettingEntry, SettingValue, TextRule } from './protocol.generated'

/** What a button offers to pick from. */
export interface Choices {
  title: string
  rows: ReadonlyArray<{ label: string; detail?: string; checked?: boolean; pick(): void }>
}

export interface Field {
  readonly el: HTMLElement
  readonly entry: SettingEntry
  /** Show the server's problem with this setting, or clear it. */
  setError(message: string | null): void
  /** Put focus where its value is changed. */
  focus(): void
}

export interface FieldOptions {
  /** Whether the asker may change settings at all. */
  editable: boolean
  /** What it holds now: the server's value, or one changed here and not saved. */
  value: SettingValue
  icon: IconRenderer
  /** Told each value it is given. */
  onInput(value: SettingValue): void
  /** Put the setting back to what the layer below says. */
  onReset(): void
  /** Open a menu at a button. */
  choose(button: HTMLElement, choices: Choices): void
}

/** When a change takes effect, when that is not at once. */
export const EFFECTS: Readonly<Record<SettingEntry['effect'], string>> = {
  live: '',
  next_connection: 'After it connects again',
  next_device: 'On the next device',
  restart: 'After a restart',
}

export const same = (one: SettingValue, other: SettingValue): boolean => JSON.stringify(one) === JSON.stringify(other)

/** What a setting is called: its plain words, or its name from an older server. */
export const nameOf = (entry: SettingEntry): string => entry.said || entry.path

/** Whether config.toml itself holds the value, so that it can be put back. */
const held = (entry: SettingEntry): boolean => entry.origin.layer === 'file' || entry.origin.layer === 'scope'

let made = 0

/** What a value is called, for one that has a name of its own. */
function called(entry: SettingEntry, value: SettingValue): string {
  return entry.names?.find((name) => name.value === value)?.said ?? String(value)
}

const EMPTY = 'Empty'

/** A value as a person reads it where it cannot be changed. */
function readable(entry: SettingEntry, value: SettingValue): string {
  if (typeof value === 'boolean') return value ? 'On' : 'Off'
  if (Array.isArray(value)) return value.join(', ') || EMPTY
  return value === '' ? EMPTY : typeof value === 'number' ? counting(entry, value) : called(entry, value)
}

/** A number and what it counts; "a second" is short beside it. */
const counting = (entry: SettingEntry, value: SettingValue): string =>
  (entry.unit && typeof value === 'number' ? `${String(value)} ${entry.unit.replace(' a second', '/s')}` : String(value))

/** How far one press of less or more goes: a large range is not walked one by one. */
export function stepOf(low: number, high: number): number {
  const range = high - low
  return range > 2000 ? 500 : range > 300 ? 50 : range > 90 ? 5 : 1
}

interface Control {
  /** What stands at the end of the row. */
  el: HTMLElement
  /** What has focus and says whether it is in order. */
  input: HTMLElement
}

type Build = (entry: SettingEntry, options: FieldOptions) => Control

const flag: Build = (_entry, { value, onInput }) => {
  const input = pressable('smv-switch')
  input.setAttribute('role', 'switch')
  input.setAttribute('aria-checked', String(value === true))
  input.append(element('i'))
  input.addEventListener('click', () => {
    const on = input.getAttribute('aria-checked') !== 'true'
    input.setAttribute('aria-checked', String(on))
    onInput(on)
  })
  return { el: input, input }
}

function whole(entry: SettingEntry, { low, high }: { low: number; high: number }, options: FieldOptions): Control {
  const el = element('span', 'smv-number')
  const box = element('span', 'smv-number-value')
  const input = element('input')
  input.type = 'text'
  input.inputMode = 'numeric'
  input.autocomplete = 'off'
  let value = options.value

  const button = (by: 1 | -1) => {
    const node = pressable('smv-icon')
    node.innerHTML = options.icon(by > 0 ? 'plus' : 'minus')
    node.setAttribute('aria-label', `${by > 0 ? 'More' : 'Less'}: ${nameOf(entry)}`)
    node.addEventListener('click', () => walk(by))
    return node
  }
  const less = button(-1)
  const more = button(1)

  function paint(): void {
    const writing = input === (input.getRootNode() as Document | ShadowRoot).activeElement
    input.value = writing ? String(value) : counting(entry, value)
    // The box is as wide as what it says, which an input by itself is not.
    box.dataset.said = input.value
    less.disabled = typeof value === 'number' && value <= low
    more.disabled = typeof value === 'number' && value >= high
  }
  function put(next: SettingValue): void {
    value = next
    options.onInput(next)
  }
  function walk(by: 1 | -1): void {
    const from = typeof value === 'number' ? value : Number(entry.value)
    put(Math.max(low, Math.min(high, from + by * stepOf(low, high))))
    paint()
  }
  input.addEventListener('focus', () => {
    paint()
    input.select()
  })
  input.addEventListener('blur', paint)
  input.addEventListener('input', () => {
    const typed = input.value.trim()
    box.dataset.said = input.value
    // Not a number is sent as the text it is, so the server says what is wrong with it rather than the page guessing.
    put(/^-?\d+$/.test(typed) ? Number(typed) : typed)
  })
  input.addEventListener('keydown', (event) => {
    if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return
    event.preventDefault()
    walk(event.key === 'ArrowUp' ? 1 : -1)
  })
  box.append(input)
  el.append(less, box, more)
  paint()
  return { el, input }
}

function choice(entry: SettingEntry, offered: readonly string[], options: FieldOptions, other?: () => void): Control {
  const input = pressable('smv-choice')
  const said = element('b')
  let value = options.value
  input.setAttribute('aria-haspopup', 'menu')
  input.setAttribute('aria-expanded', 'false')
  input.append(said)
  input.insertAdjacentHTML('beforeend', options.icon('choose'))
  const paint = () => {
    said.textContent = called(entry, value)
    input.setAttribute('aria-label', `${nameOf(entry)}: ${said.textContent}`)
  }
  input.addEventListener('click', () => {
    const rows = [...new Set([...offered, String(value)])].map((option) => ({
      label: called(entry, option),
      checked: option === value,
      pick() {
        value = option
        paint()
        options.onInput(option)
      },
    }))
    options.choose(input, { title: nameOf(entry), rows: other ? [...rows, { label: 'Another one', pick: other }] : rows })
  })
  paint()
  return { el: input, input }
}

function text(rule: TextRule, { value, onInput }: FieldOptions): Control {
  const input = element('input', 'smv-text')
  input.type = 'text'
  input.maxLength = rule.max_length
  input.placeholder = EMPTY
  input.value = String(value)
  input.spellcheck = false
  input.autocomplete = 'off'
  input.addEventListener('input', () => onInput(input.value.trim()))
  return { el: input, input }
}

const origins: Build = (_entry, { value, onInput }) => {
  const input = element('textarea', 'smv-text')
  const fit = () => { input.rows = Math.max(1, input.value.split('\n').length) }
  input.placeholder = EMPTY
  input.spellcheck = false
  input.value = Array.isArray(value) ? value.join('\n') : ''
  fit()
  input.addEventListener('input', () => {
    fit()
    onInput(input.value.split(/[\n,]/).map((line) => line.trim()).filter(Boolean))
  })
  return { el: input, input }
}

function control(entry: SettingEntry, options: FieldOptions, other: (rule: TextRule) => void): Control {
  const { rule } = entry
  if (rule.kind === 'flag') return flag(entry, options)
  if (rule.kind === 'whole') return whole(entry, rule, options)
  if (rule.kind === 'choice') return choice(entry, rule.options, options)
  if (rule.kind === 'origins') return origins(entry, options)
  // Values to pick from, such as the connectors installed; any other the rule allows may still be typed.
  if (rule.suggestions?.length) return choice(entry, rule.suggestions, options, () => other(rule))
  return text(rule, options)
}

/** Why a setting cannot be changed here, in a few words; the server's own, where it is not a variable that sets it. */
const lockedBy = ({ layer, detail }: SettingEntry['origin'], locked: string): string =>
  (layer === 'environment' && detail ? `Set by ${detail}. Change it there` : locked)

/** The server's words about a value, without the name they begin with: they stand at the setting. */
function plainly(entry: SettingEntry, message: string): string {
  const rest = message.startsWith(`${entry.path} `) ? message.slice(entry.path.length + 1) : message
  return rest.charAt(0).toUpperCase() + rest.slice(1)
}

export function renderField(entry: SettingEntry, options: FieldOptions): Field {
  made += 1
  const id = `smv-setting-${made}`
  const fixed = !options.editable || entry.locked !== null
  let changed = !same(options.value, entry.value)
  let problem: string | null = null

  const el = element('div', 'smv-setting')
  el.dataset.smvSetting = entry.path

  const words = element('div', 'smv-setting-said')
  const name = element('label', '', nameOf(entry))
  name.id = `${id}-name`
  const title = element('strong')
  title.append(name)
  if (entry.sensitive) title.append(element('u', '', 'needs you at the terminal'))
  const error = element('em')
  error.setAttribute('role', 'alert')
  const hint = element('i')
  hint.id = `${id}-hint`
  words.append(title, error, hint)
  // From an older server the name is the title already.
  if (entry.said) {
    const file = element('code', '', entry.path)
    file.title = entry.doc
    words.append(file)
  }

  const reset = pressable('smv-link', 'Reset')
  reset.setAttribute('aria-label', `Reset ${nameOf(entry)}`)
  reset.title = `Put ${entry.path} back to what applies without it`
  reset.addEventListener('click', () => options.onReset())

  let current: Control | null = null

  function paint(): void {
    const first = entry.locked === null ? (entry.said ? entry.hint : entry.doc) : lockedBy(entry.origin, entry.locked)
    const helps = [first, changed ? EFFECTS[entry.effect] : ''].filter(Boolean).join('. ')
    hint.textContent = helps
    hint.hidden = helps === '' || problem !== null
    error.textContent = problem ?? ''
    error.hidden = problem === null
    el.toggleAttribute('data-invalid', problem !== null)
    el.toggleAttribute('data-changed', changed || held(entry))
    reset.hidden = fixed || changed || !held(entry)
    current?.input.setAttribute('aria-invalid', String(problem !== null))
  }

  const told: FieldOptions = {
    ...options,
    onInput(value) {
      changed = !same(value, entry.value)
      problem = null
      paint()
      options.onInput(value)
    },
  }

  /** Stand a control at the end of the row, in place of the one that was there. */
  function stand(next: Control): void {
    current?.el.remove()
    current = next
    el.toggleAttribute('data-wide', next.input.classList.contains('smv-text'))
    next.input.id = id
    // A choice says its value with its name; the others are named by the row's words.
    if (!next.input.hasAttribute('aria-label')) next.input.setAttribute('aria-labelledby', name.id)
    next.input.setAttribute('aria-describedby', hint.id)
    el.append(next.el)
  }

  el.append(words, reset)
  if (fixed) {
    el.append(element('span', 'smv-setting-fixed', readable(entry, options.value)))
  } else {
    name.htmlFor = id
    stand(control(entry, told, (rule) => {
      stand(text(rule, { ...told, value: '' }))
      current!.input.focus()
    }))
  }
  paint()

  return {
    el,
    entry,
    setError(message) {
      problem = message === null ? null : plainly(entry, message)
      paint()
    },
    focus: () => current?.input.focus(),
  }
}
