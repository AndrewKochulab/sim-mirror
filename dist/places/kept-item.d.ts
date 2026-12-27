import type { IconRenderer } from '../icons';
import type { Layers } from '../popover';
import type { Recording } from '../protocol.generated';
import type { KeptFiles, Offer } from './kept-files';
export interface KeptItemOptions {
    root: HTMLElement;
    icon: IconRenderer;
    layers: Layers;
    files: KeptFiles;
    /** What the server can do with what is kept. */
    offers(): readonly Offer[];
    now(): number;
}
export interface KeptItem {
    open(one: Recording, from: HTMLElement): void;
    close(): void;
    destroy(): void;
}
export declare function createKeptItem({ root, icon, layers, files, offers, now }: KeptItemOptions): KeptItem;
