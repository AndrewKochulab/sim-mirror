// SPDX-License-Identifier: Apache-2.0
/**
 * What opens over or beside the device, a script of its own (`places.js`): most who watch a device never open any of it,
 * so it is loaded the first time one is (`load-places.ts`).
 */
import { createSettingsPanel } from './settings-panel'
import places from './styles/places.css?inline'
import saved from './styles/saved.css?inline'
import settings from './styles/settings.css?inline'
import walkthroughs from './styles/walkthroughs.css?inline'

export { createSettingsPanel }

export const PLACES_CSS: string = [places, saved, settings, walkthroughs].join('\n')
