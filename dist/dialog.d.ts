import type { IconRenderer } from './icons';
import { type Layers } from './popover';
export interface DialogButton {
    label: string;
    main?: boolean;
    /** It takes something away. */
    bad?: boolean;
    /** It is under way: it cannot be pressed again. */
    off?: boolean;
    /** What it does; it closes the dialog when absent. */
    press?(): void;
}
export interface DialogContent {
    title: string;
    help?: string;
    /** Markup the caller made safe. */
    body?: string;
    buttons: readonly DialogButton[];
    /** It has something to look at, which needs the room. */
    wide?: boolean;
}
export interface DialogOptions {
    root: HTMLElement;
    icon: IconRenderer;
    layers: Layers;
    onClose?(): void;
}
export interface Dialog {
    readonly isOpen: boolean;
    /** What it is drawn in, for whoever listens to its content. */
    readonly panel: HTMLElement;
    /** Open it from a button, which gets focus back. */
    open(from: HTMLElement, content: DialogContent): void;
    /** Say something else in it; nothing while it is closed. */
    draw(content: DialogContent): void;
    close(): void;
    destroy(): void;
}
export declare function createDialog({ root, icon, layers, onClose }: DialogOptions): Dialog;
