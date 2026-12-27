/**
 * A menu or panel that opens over the screen: shown and hidden with its toggle's `aria-expanded`, and closed by Escape
 * or -- unless told otherwise -- by a press anywhere outside it. A menu is also closed by Tab and walked with the arrow
 * keys, Home, End and the first letter of a row; a dialog (`menu: false`) leaves those keys to its own fields.
 *
 * A menu stands at the button that opened it: under it, or above it from the lower half of the view, with the left edges
 * equal -- the right ones where it would otherwise leave the view, which it never does. On a phone it is a sheet at the
 * foot of the view, as a dialog is there, and is drawn down to close it (`sheet.ts`).
 *
 * While any one is open its `Layers` say so, and the screen's input holds back (`viewer-input.ts`): a key typed into an
 * open menu, or the press that closes it, is the person talking to the menu, not to the device. Escape is heard in the
 * capture phase on the viewer's root, before the screen's own handler, which keeps every key it sees from the page.
 */
/** Why an open popover closed. Escape, and a row chosen, give focus back to the button that opened it; the others leave it
 * where the person put it. */
export type DismissReason = 'escape' | 'chosen' | 'outside' | 'tab' | 'toggle' | 'api';
/** What is open over the screen right now. */
export interface Layers {
    readonly open: boolean;
    /** The one opened last, over the others: what Escape closes first. */
    readonly top: object | null;
    add(layer: object): void;
    remove(layer: object): void;
}
export declare function createLayers(): Layers;
/** Stand a menu at its button, inside the view. */
export declare function placeAt(root: HTMLElement, button: HTMLElement, panel: HTMLElement): void;
export interface PopoverOptions {
    /** The viewer's root: keys anywhere inside it reach an open popover first. */
    root: HTMLElement;
    toggle: HTMLElement;
    panel: HTMLElement;
    layers: Layers;
    /** Which of the panel's elements the arrow keys walk. */
    items?: string;
    /** A menu, whose rows the arrow keys walk and which Tab closes; true when absent. */
    menu?: boolean;
    /** Closed by a press outside it; true when absent. A dialog holding a half-made change is not. */
    outside?: boolean;
    onClose?(reason: DismissReason): void;
}
export interface Popover {
    readonly isOpen: boolean;
    /** Open it, at its toggle -- or at `from`, another button that leads here, which then gets focus back. */
    open(from?: HTMLElement): void;
    /** Stand it where it belongs again, after its rows changed. */
    place(): void;
    close(reason?: DismissReason): void;
    /** Focus an item: the checked one, else the first, or the first or last. Nothing when there is none. */
    focusItem(which: 'checked' | 'first' | 'last'): void;
    destroy(): void;
}
export declare function createPopover({ root, toggle, panel, layers, items, menu, outside, onClose }: PopoverOptions): Popover;
