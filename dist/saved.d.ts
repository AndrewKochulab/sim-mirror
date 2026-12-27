import type { Shelf, ShelfOptions } from './places/shelf';
export interface SavedOptions extends ShelfOptions {
    tell(message: string): void;
}
export interface Saved extends Shelf {
    /** Whether there is a list to open. */
    readonly offered: boolean;
}
export declare function createSaved(options: SavedOptions): Saved;
