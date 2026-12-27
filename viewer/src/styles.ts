// SPDX-License-Identifier: Apache-2.0
/**
 * The viewer's styles, one file for each part of it, put where a viewer is drawn: into its shadow root, or once into the
 * document's head. What opens over or beside the device brings its own when it is loaded (`places.ts`).
 */
import bar from './styles/bar.css?inline'
import frame from './styles/frame.css?inline'
import motion from './styles/motion.css?inline'
import narrow from './styles/narrow.css?inline'
import notes from './styles/notes.css?inline'
import stage from './styles/stage.css?inline'
import values from './styles/values.css?inline'

export const STYLE_ID = 'sim-mirror-styles'
/** The order counts: a later part wins over an earlier one. */
export const VIEWER_CSS: string = [values, frame, stage, bar, notes, motion, narrow].join('\n')

const adopted = new WeakMap<Document | ShadowRoot, Set<string>>()

/** Put styles where `node` is drawn, once, after those already there. */
export function adoptStyles(node: Node, css: string = VIEWER_CSS): void {
  const root = node.getRootNode()
  const target = root instanceof ShadowRoot ? root : document
  const there = adopted.get(target) ?? new Set()
  adopted.set(target, there)
  if (there.has(css)) return
  there.add(css)
  const style = document.createElement('style')
  if (css === VIEWER_CSS) style.id = STYLE_ID
  style.textContent = css
  if (target === document) document.head.append(style)
  else if (css === VIEWER_CSS) target.prepend(style)
  else target.append(style)
}
