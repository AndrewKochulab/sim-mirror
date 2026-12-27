// SPDX-License-Identifier: Apache-2.0
/** Loads what opens over or beside the device (`places.ts`), with its styles, the first time any of it is opened. */
import { adoptStyles } from './styles'

export type Places = typeof import('./places')

/** What is said when it does not come. */
export const NOT_LOADED = 'It could not be loaded. Load the page again.'

export async function loadPlaces(el: Node): Promise<Places> {
  const places = await import('./places')
  adoptStyles(el, places.PLACES_CSS)
  return places
}
