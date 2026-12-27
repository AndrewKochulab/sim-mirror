// SPDX-License-Identifier: Apache-2.0
/**
 * The page of states. `?state=ready&look=dark&form=wide` is one state and nothing else, as large as the window: what a
 * person opens, and a tool takes a picture of. Without `state` it is the list, with the chosen one beside it at the size
 * of its form.
 */
import { mount, type Mounted } from './mount'
import { FORMS, GROUPS, LOOKS, SIZES, STATES, stateOf, type Form, type Look, type State } from './state'

export interface Asked {
  state: State | undefined
  look: Look
  form: Form
}

const one = <T extends string>(of: readonly T[], value: string | null): T => (of.includes(value as T) ? (value as T) : of[0])

export function asked(search: string): Asked {
  const query = new URLSearchParams(search)
  return { state: stateOf(query.get('state')), look: one(LOOKS, query.get('look')), form: one(FORMS, query.get('form')) }
}

export const addressOf = (state: State, look: Look, form: Form): string => `?state=${state.id}&look=${look}&form=${form}`

/** One state by itself. */
export function drawState(host: HTMLElement, { state, look, form }: Asked & { state: State }): Mounted {
  document.title = `${state.title}, ${look}, ${form}`
  document.documentElement.dataset.look = look
  const drawn = mount(host, state, { look, form })
  // A tool waits for this before it takes its picture, and a broken state says so in place of standing still.
  drawn.stands.then(
    () => { host.dataset.stands = 'yes' },
    (error: Error) => { host.dataset.stands = error.message },
  )
  return drawn
}

function link(state: State, look: Look, form: Form): HTMLElement {
  const row = document.createElement('a')
  row.href = addressOf(state, look, form)
  row.textContent = state.title
  row.dataset.state = state.id
  return row
}

/** The list, and the state chosen in it. */
export function drawList(host: HTMLElement): void {
  let look: Look = LOOKS[0]
  let form: Form = FORMS[0]
  let state = STATES[0]
  const list = document.createElement('nav')
  const choices = document.createElement('header')
  const frame = document.createElement('iframe')
  frame.title = 'The state'

  function paint(): void {
    list.replaceChildren(...GROUPS.flatMap((group) => {
      const title = document.createElement('h2')
      title.textContent = group.title
      return [title, ...group.states.filter((each) => !each.only || (each.only as readonly Form[]).includes(form))
        .map((each) => link(each, look, form))]
    }))
    for (const row of list.querySelectorAll('a')) row.toggleAttribute('aria-current', row.dataset.state === state.id)
    for (const button of choices.querySelectorAll('button')) {
      button.setAttribute('aria-pressed', String(button.value === look || button.value === form))
    }
    frame.width = String(SIZES[form].w)
    frame.height = String(SIZES[form].h)
    frame.src = addressOf(state, look, form)
  }

  for (const value of [...LOOKS, ...FORMS]) {
    const button = document.createElement('button')
    button.type = 'button'
    button.value = value
    button.textContent = value[0].toUpperCase() + value.slice(1)
    button.onclick = () => {
      if (LOOKS.includes(value as Look)) look = value as Look
      else form = value as Form
      paint()
    }
    choices.append(button)
  }
  list.onclick = (event) => {
    const row = (event.target as HTMLElement).closest<HTMLElement>('a')
    // A press with a key held opens the state by itself, as any link does.
    if (!row || event.metaKey || event.ctrlKey || event.shiftKey) return
    event.preventDefault()
    state = stateOf(row.dataset.state!)!
    paint()
  }
  const side = document.createElement('main')
  side.append(choices, frame)
  host.classList.add('is-list')
  host.append(list, side)
  paint()
}

export function open(host: HTMLElement, search: string): void {
  const wanted = asked(search)
  if (wanted.state) drawState(host, { ...wanted, state: wanted.state })
  else drawList(host)
}
