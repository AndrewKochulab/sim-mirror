// SPDX-License-Identifier: Apache-2.0
/**
 * The viewer's styles, one file for each part of it, put where a viewer is drawn: into its shadow root, or once into the
 * document's head.
 */
import bar from './styles/bar.css?inline'
import frame from './styles/frame.css?inline'
import motion from './styles/motion.css?inline'
import notes from './styles/notes.css?inline'
import places from './styles/places.css?inline'
import saved from './styles/saved.css?inline'
import settings from './styles/settings.css?inline'
import stage from './styles/stage.css?inline'
import values from './styles/values.css?inline'
import walkthroughs from './styles/walkthroughs.css?inline'

export const STYLE_ID = 'sim-mirror-styles'
/** The order counts: a later part wins over an earlier one. */
export const VIEWER_CSS: string = [
  values, frame, stage, bar, notes, places, saved, settings, walkthroughs, motion,
].join('\n')

const adopted = new WeakSet<Document | ShadowRoot>()

export function adoptStyles(node: Node): void {
  const root = node.getRootNode()
  const target = root instanceof ShadowRoot ? root : document
  if (adopted.has(target)) return
  adopted.add(target)
  const style = document.createElement('style')
  style.id = STYLE_ID
  style.textContent = VIEWER_CSS
  if (target instanceof ShadowRoot) target.prepend(style)
  else document.head.appendChild(style)
}
