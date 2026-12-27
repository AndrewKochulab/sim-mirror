/**
 * What opens over or beside the device, a script of its own (`places.js`): most who watch a device never open any of it,
 * so it is loaded the first time one is (`load-places.ts`).
 */
import { createDialog } from './dialog';
import { createPlaceMenu } from './place-menu';
import { createShelf } from './places/shelf';
import { createSettingsPanel } from './settings-panel';
import { touchDialog } from './touch-dialog';
export { createDialog, createPlaceMenu, createSettingsPanel, createShelf, touchDialog };
export declare const PLACES_CSS: string;
