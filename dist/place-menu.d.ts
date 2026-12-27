/**
 * *Where it is*: where the device believes it is -- a few places to choose from, a walk through one of them, or wherever
 * it is by itself -- set as an agent's `sim_device` sets it, and put back when the device is let go.
 */
import type { IconRenderer } from './icons';
import type { Note } from './note';
import { type Layers } from './popover';
import type { DeviceChange } from './transport';
type Point = readonly [latitude: number, longitude: number];
export declare const PLACES: ReadonlyArray<[name: string, point: Point]>;
export interface PlaceMenuOptions {
    root: HTMLElement;
    toggle: HTMLButtonElement;
    panel: HTMLElement;
    layers: Layers;
    note: Note;
    icon: IconRenderer;
    changeDevice(change: DeviceChange): Promise<string>;
}
export interface PlaceMenu {
    /** Open it at its button, or at another that leads here; or close it. */
    open(from?: HTMLElement): void;
    close(): void;
    destroy(): void;
}
export declare function createPlaceMenu(options: PlaceMenuOptions): PlaceMenu;
export {};
