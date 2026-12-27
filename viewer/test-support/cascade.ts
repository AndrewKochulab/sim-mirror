// SPDX-License-Identifier: Apache-2.0
/**
 * What the viewer's style sheets say of one element, for tests: jsdom lays nothing out, and orders no rules by how much
 * they say of an element. The rules are the browser's own, read once; those inside an `@media` are left out.
 */
import { PLACES_CSS } from '../src/places'
import { VIEWER_CSS } from '../src/styles'

interface Rule {
  selector: string
  pseudo: string
  weight: number
  style: CSSStyleDeclaration
}

/** Cut at a comma that stands in no bracket. */
function parts(text: string): string[] {
  const found: string[] = []
  let depth = 0
  let from = 0
  for (let at = 0; at <= text.length; at++) {
    if ('(['.includes(text[at] ?? ' ')) depth++
    if (')]'.includes(text[at] ?? ' ')) depth--
    if (at === text.length || (text[at] === ',' && depth === 0)) {
      found.push(text.slice(from, at).trim())
      from = at + 1
    }
  }
  return found
}

/** How much a selector says: a class, an attribute or a state a thousand, an element one. */
export function weightOf(selector: string): number {
  const open = /:(where|is|not|has)\(/.exec(selector)
  if (open) {
    let end = open.index + open[0].length
    for (let depth = 1; depth; end++) depth += selector[end] === '(' ? 1 : selector[end] === ')' ? -1 : 0
    const inside = parts(selector.slice(open.index + open[0].length, end - 1)).map(weightOf)
    return (open[1] === 'where' ? 0 : Math.max(...inside)) + weightOf(selector.slice(0, open.index) + selector.slice(end))
  }
  const strong = /\.[\w-]+|\[[^\]]*\]|(?<!:):(?!:)[\w-]+(\([^)]*\))?/g
  const rest = selector.replace(strong, ' ')
  return (selector.match(strong)?.length ?? 0) * 1000 + (rest.match(/::[\w-]+|[a-z][\w]*/g)?.length ?? 0)
}

function read(): Rule[] {
  const style = document.createElement('style')
  style.textContent = `${VIEWER_CSS}\n${PLACES_CSS}`
  document.head.append(style)
  const rules = [...style.sheet!.cssRules].filter((rule): rule is CSSStyleRule => 'selectorText' in rule)
    .flatMap((rule) => parts(rule.selectorText).map((whole) => {
      const [, selector, pseudo] = /^(.*?)(::[\w-]+)?$/.exec(whole)!
      return { selector: selector || '*', pseudo: pseudo ?? '', weight: weightOf(whole), style: rule.style }
    }))
  style.remove()
  return rules
}

const RULES = read()

/** Every rule that sets one of these, for whoever looks for what is too large. */
export const rulesOf = (names: readonly string[]) => RULES.filter(({ style }) => names.some((name) => style.getPropertyValue(name)))

const known = new Map<string, readonly Rule[]>()

/** What this property comes to on an element, or on what stands `::before` or `::after` it; '' when no rule sets it. */
export function valueOf(element: Element, name: string, pseudo = ''): string {
  const key = `${name} ${pseudo}`
  if (!known.has(key)) {
    known.set(key, RULES.filter((rule) => rule.pseudo === pseudo && rule.style.getPropertyValue(name))
      .map((rule, at) => ({ rule, at })).sort((a, b) => b.rule.weight - a.rule.weight || b.at - a.at).map(({ rule }) => rule))
  }
  return known.get(key)!.find((rule) => element.matches(rule.selector))?.style.getPropertyValue(name) ?? ''
}
