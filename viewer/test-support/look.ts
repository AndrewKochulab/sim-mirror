// SPDX-License-Identifier: Apache-2.0
/**
 * What the viewer's look comes to on a page: the values of `styles/values.css` with their `var()`s followed, since
 * jsdom follows none. `hosted` is what the page sets around the viewer.
 */
import { VIEWER_CSS } from '../src/styles'

export type Look = 'dark' | 'light'

const declared = (selector: string): Map<string, string> => {
  const at = VIEWER_CSS.indexOf(`${selector} {`)
  if (at < 0) throw new Error(`no rule for ${selector}`)
  const body = VIEWER_CSS.slice(at, VIEWER_CSS.indexOf('\n}', at)).replace(/\/\*[\s\S]*?\*\//g, '')
  return new Map([...body.matchAll(/--smv-([\w-]+):\s*([^;]+);/g)].map(([, name, value]) => [name, value]))
}

/** The end of the bracket that opens at `from`. */
function closing(text: string, from: number): number {
  let depth = 0
  for (let at = from; at < text.length; at++) {
    if (text[at] === '(') depth++
    else if (text[at] === ')' && --depth === 0) return at
  }
  throw new Error(`a bracket is not closed: ${text}`)
}

export function lookOf(look: Look, hosted: Record<string, string> = {}): Record<string, string> {
  const own = declared(':host,\n.smv')
  if (look === 'light') for (const [name, value] of declared('.smv[data-look="light"]')) own.set(name, value)

  function follow(value: string): string {
    const at = value.indexOf('var(')
    if (at < 0) return value
    const end = closing(value, at + 3)
    const inside = value.slice(at + 4, end)
    const comma = inside.indexOf(',')
    const name = (comma < 0 ? inside : inside.slice(0, comma)).trim()
    const found = name.startsWith('--smv-') ? own.get(name.slice(6)) : hosted[name.replace('--sim-mirror-', '')]
    const next = found ?? (comma < 0 ? '' : inside.slice(comma + 1).trim())
    return follow(value.slice(0, at) + next + value.slice(end + 1))
  }
  return Object.fromEntries([...own].map(([name, value]) => [name, follow(value)]))
}
