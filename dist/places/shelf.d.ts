/** All there is of the films and pictures kept: the place beside the device, the look at one, and what is done with them. */
import type { HostAction } from '../host';
import type { IconRenderer } from '../icons';
import type { Layers } from '../popover';
import type { Recording, RecordingList } from '../protocol.generated';
import type { Toast } from '../toast';
import type { KeptCalls } from '../transport';
export interface ShelfOptions {
    root: HTMLElement;
    /** The row the device stands in. */
    row: HTMLElement;
    /** What opens and closes it. */
    toggle: HTMLElement;
    icon: IconRenderer;
    layers: Layers;
    toast: Toast;
    calls?: KeptCalls;
    /** The recordings kept, of a transport without the calls. */
    recordings?(): Promise<RecordingList>;
    file(name: string): Promise<Blob>;
    onChange(): void;
    /** What the page around the view can do with one. */
    actions?: readonly HostAction[];
}
export interface Shelf {
    toggle(): void;
    /** Look at one: a film that was just kept, or one by its id. */
    look(which: Recording | string, from: HTMLElement): void;
    /** Show one in the Finder. */
    show(id: string): void;
    /** Something was kept, or is being made. */
    changed(): void;
    destroy(): void;
}
export declare function createShelf({ root, row, toggle, icon, layers, toast, calls, recordings, file, actions, onChange }: ShelfOptions): Shelf;
