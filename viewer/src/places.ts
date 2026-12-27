// SPDX-License-Identifier: Apache-2.0
/**
 * What opens over or beside the device, a script of its own (`places.js`): most who watch a device never open any of it,
 * so it is loaded the first time one is (`load-places.ts`).
 */
import { createDialog } from './dialog'
import { createPlaceMenu } from './place-menu'
import { createKeptFiles } from './places/kept-files'
import { createKeptItem } from './places/kept-item'
import { savedPlace } from './places/saved'
import { createSide } from './places/side'
import { createSettingsPanel } from './settings-panel'
import dialog from './styles/dialog.css?inline'
import places from './styles/places.css?inline'
import saved from './styles/saved.css?inline'
import settings from './styles/settings.css?inline'
import walkthroughs from './styles/walkthroughs.css?inline'
import { touchDialog } from './touch-dialog'

export { createDialog, createKeptFiles, createKeptItem, createPlaceMenu, createSettingsPanel, createSide, savedPlace, touchDialog }

export const PLACES_CSS: string = [places, dialog, saved, settings, walkthroughs].join('\n')
