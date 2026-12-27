import type { HostAction } from './host';
import type { Row } from './menu';
import type { Capability, Device, PanelButton } from './protocol.generated';
export interface MoreState {
    device: Device | null;
    capabilities: readonly Capability[] | null;
    narrow: boolean;
    dark: boolean;
    /** The device's buttons the bar has no room for. */
    buttons: readonly PanelButton[];
    /** Which menus of the bar are there; a narrow view opens them from here. */
    menus: {
        display: boolean;
        where: boolean;
        settings: boolean;
    };
    /** Turning it, where there is a call for it and the bar has no room. */
    turn: boolean;
    /** This page can read what was copied. */
    clipboard: boolean;
    /** For a view that can show any of the scope's devices: the one it shows instead of the scope's own, and that own. */
    tab: {
        pinned: string | null;
        own: string | null;
    } | null;
    /** Where the view would go: out of the page into a window, or back; null where it cannot. */
    place: 'window' | 'dock' | null;
    pageHref: string | null;
    /** What the page around the view can do. */
    actions: readonly HostAction[];
}
export declare function moreRows(state: MoreState): Row[][];
