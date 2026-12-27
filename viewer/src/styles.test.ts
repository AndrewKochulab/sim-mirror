// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest'
import { lookOf, type Look } from '../test-support/look'
import { adoptStyles, STYLE_ID, VIEWER_CSS } from './styles'

const LOOKS: Look[] = ['dark', 'light']
/** The names a page could set before there was a light look. */
const OLD = ['surface', 'surface-sunken', 'border', 'text', 'text-muted', 'accent', 'on-accent']
/** The newer names, each with the older one it follows. */
const FOLLOWS: Array<[name: string, older: string]> = [
  ['ground', 'surface-sunken'], ['border-subtle', 'border'], ['border-strong', 'border'], ['text-quiet', 'text-muted'],
  ['text-off', 'text-muted'], ['accent-text', 'accent'], ['focus', 'accent'], ['cursor', 'accent'],
  ['cursor-text', 'on-accent'],
]

describe('the look', () => {
  it('is dark or light by itself, and says something else for each colour in each', () => {
    const dark = lookOf('dark')
    const light = lookOf('light')
    expect(dark.surface).toBe('#1f2027')
    expect(light.surface).toBe('#ffffff')
    for (const name of ['ground', 'surface-sunken', 'surface', 'border', 'text', 'text-muted', 'accent', 'accent-text',
      'success', 'warning', 'danger', 'shadow']) {
      expect(light[name], name).not.toBe(dark[name])
    }
    expect(Object.keys(light)).toEqual(Object.keys(dark))
    expect(Object.values(dark).filter((value) => !value || value.includes('var('))).toEqual([])
  })

  it.each(LOOKS)('leaves a colour set around the viewer to the page, in its %s look', (look) => {
    const names = Object.keys(lookOf(look))
    const hosted = Object.fromEntries(names.map((name) => [name, `host-${name}`]))
    expect(lookOf(look, hosted)).toEqual(hosted)
  })

  it.each(LOOKS)('has a newer name follow the older one a page sets, in its %s look', (look) => {
    const hosted = Object.fromEntries(OLD.map((name) => [name, `host-${name}`]))
    const drawn = lookOf(look, hosted)
    for (const [name, older] of FOLLOWS) expect(drawn[name], name).toBe(`host-${older}`)
    for (const name of ['lift', 'hover', 'field']) expect(drawn[name], name).toContain('host-text')
  })

  it.each(LOOKS)('draws no box of its own in a page that sets only a surface and its text, in its %s look', (look) => {
    const drawn = lookOf(look, { surface: 'white', text: 'black' })
    expect([drawn.ground, drawn['surface-sunken'], drawn.surface]).toEqual(['white', 'white', 'white'])
    for (const name of ['lift', 'hover', 'field']) expect(drawn[name], name).toMatch(/^color-mix\(in \w+, black [\d.]+%, transparent\)$/)
  })

  it('asks for no font and nothing else from anywhere: a page that wants its letters imports them', () => {
    expect(VIEWER_CSS).not.toMatch(/@font-face|@import|url\(/)
    expect(lookOf('dark').font).toMatch(/^"Geist", -apple-system,/)
    expect(lookOf('dark')['font-mono']).toMatch(/^"Geist Mono", ui-monospace,/)
  })

  it('stands where the viewer is drawn, once, and before what is loaded later', () => {
    const host = document.createElement('div')
    const shadow = host.attachShadow({ mode: 'open' })
    const view = shadow.appendChild(document.createElement('div'))
    for (const css of [undefined, '.later {}', undefined, '.later {}']) adoptStyles(view, css)
    expect([...shadow.children].map((one) => one.id || one.textContent)).toEqual([STYLE_ID, '', '.later {}'])
    const page = document.createElement('div')
    for (const css of [undefined, '.later {}', '.later {}']) adoptStyles(page, css)
    expect([...document.head.querySelectorAll('style')].map((one) => one.id || one.textContent)).toEqual([STYLE_ID, '.later {}'])
  })
})
