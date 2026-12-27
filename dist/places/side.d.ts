import type { IconName, IconRenderer } from '../icons';
/** One place in it, drawn when its tab is chosen and taken away with it. */
export interface Place {
    id: string;
    label: string;
    icon: IconName;
    draw(into: HTMLElement): Drawn;
}
export interface Drawn {
    /** What it shows may have changed. */
    refresh?(): void;
    destroy(): void;
}
export interface SideOptions {
    root: HTMLElement;
    /** The row the device stands in. */
    row: HTMLElement;
    icon: IconRenderer;
    places: readonly Place[];
    onChange(open: boolean): void;
}
export interface Side {
    readonly isOpen: boolean;
    open(id?: string): void;
    close(): void;
    refresh(): void;
    destroy(): void;
}
export declare function createSide({ root, row, icon, places, onChange }: SideOptions): Side;
