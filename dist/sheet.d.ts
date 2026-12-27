/**
 * On a phone what opens over the device is a sheet at the foot of the view (`styles/narrow.css`): a menu, a dialog, the
 * settings. A finger that takes it at its top edge and draws it down closes it, as a phone's own sheets do; let go before
 * it has come far enough, it goes back. What is pressed in it, and what scrolls in it, are not that edge.
 */
export interface SheetOptions {
    /** The viewer's root, which says how it is laid out. */
    root: HTMLElement;
    /** What opens: the sheet itself (`.smv-sheet`), or what it stands in. */
    panel: HTMLElement;
    close(): void;
}
export interface Sheet {
    destroy(): void;
}
export declare function createSheet({ root, panel, close }: SheetOptions): Sheet;
