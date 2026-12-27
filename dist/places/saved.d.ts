import type { HostAction } from '../host';
import type { IconRenderer } from '../icons';
import { type Layers } from '../popover';
import type { RecordingList } from '../protocol.generated';
import type { KeptFiles, Offer } from './kept-files';
import type { KeptItem } from './kept-item';
import type { Place } from './side';
export interface SavedOptions {
    root: HTMLElement;
    icon: IconRenderer;
    layers: Layers;
    list(): Promise<RecordingList>;
    files: KeptFiles;
    item: KeptItem;
    now(): number;
    /** What the page around the view can do with one. */
    actions?: readonly HostAction[];
    /** Told what the server can do with what is kept. */
    onOffers(offers: readonly Offer[]): void;
}
export declare function savedPlace(options: SavedOptions): Place;
