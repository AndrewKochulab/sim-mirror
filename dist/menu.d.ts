import type { IconName, IconRenderer } from './icons';
export interface Row {
    label: string;
    /** What it means, small under the label. */
    detail?: string;
    icon?: IconName;
    /** For one of several, or a switch: whether it is the one, or on. */
    checked?: boolean;
    /** A switch rather than one of several. */
    toggle?: boolean;
    /** It cannot be chosen now; it is still walked and read, with its detail saying why. */
    off?: boolean;
    /** It takes something away. */
    bad?: boolean;
    /** A page it opens beside this one, in place of anything the viewer hears. */
    href?: string;
    /** What the viewer hears of it: `{ smv: 'shutdown' }` is `data-smv="shutdown"`. */
    data: Readonly<Record<string, string>>;
}
/** What the viewer hears of a button, as its attributes. */
export declare const dataMarkup: (data: Readonly<Record<string, string>>) => string;
export declare function rowMarkup(row: Row, icon: IconRenderer): string;
/** What the rows under it are. */
export declare const headMarkup: (text: string) => string;
export declare const LINE = "<hr class=\"smv-menu-line\">";
/** Groups of rows with a line between them; a group with none is not there. */
export declare function groupsMarkup(groups: ReadonlyArray<readonly Row[]>, icon: IconRenderer): string;
