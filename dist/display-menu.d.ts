/**
 * The Display menu: how the device looks for a demo -- a demo status bar, its text size, increased contrast and, on a
 * device but a simulator, reduced motion -- changed as an agent's `sim_device` changes them, and put back the same way when the
 * device is let go. A row is offered only when the device's connector can make its change.
 *
 * The device is not asked how it looks, so the menu starts from how a device comes -- its own status bar, Large text,
 * standard contrast -- and follows what it is asked to change here. What the device did, or why not, is said in the
 * note over the screen.
 */
import type { IconRenderer } from './icons';
import type { Note } from './note';
import { type Layers } from './popover';
import type { Capability } from './protocol.generated';
import type { DeviceChange } from './transport';
/** The text sizes a person steps through, smallest first, as `sim_device` names them. */
export declare const TEXT_SIZES: readonly ["extra-small", "small", "medium", "large", "extra-large", "extra-extra-large", "extra-extra-extra-large"];
export interface DisplayMenuOptions {
    root: HTMLElement;
    toggle: HTMLButtonElement;
    panel: HTMLElement;
    layers: Layers;
    note: Note;
    icon: IconRenderer;
    changeDevice(change: DeviceChange): Promise<string>;
}
export interface DisplayMenu {
    /** What the device's connector can change, and whether it can reduce motion -- any device but a simulator: the
     * rows follow. */
    offer(capabilities: readonly Capability[], motion: boolean): void;
    readonly offered: boolean;
    /** Open it at its button, or at another that leads here; or close it. */
    open(from?: HTMLElement): void;
    destroy(): void;
}
export declare function createDisplayMenu(options: DisplayMenuOptions): DisplayMenu;
