/**
 * What a person put away for good: a note about this browser is not said again on the next page, while one about a device
 * is said again there, since a device may have changed. Kept in the browser where it lets a page keep anything.
 */
import type { PutAway } from './note';
/** Keys that begin so are about the browser. */
export declare const OF_THIS_BROWSER = "browser:";
export declare function createPutAway(storage?: () => Storage): PutAway;
