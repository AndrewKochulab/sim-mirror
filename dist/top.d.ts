import type { IconRenderer } from './icons';
import type { Connection, Device, DeviceKind, DeviceState } from './protocol.generated';
/** A device open in this view. */
export interface OpenDevice {
    /** The device this tab shows, by UDID; null for the one that follows the scope's own. */
    pin: string | null;
    /** The device it was last seen to be. */
    udid: string | null;
    name: string;
    kind: DeviceKind | null;
    connection: Connection | null;
    tablet: boolean;
    state: DeviceState;
    recording: boolean;
}
export declare const NO_NAME = "iOS Simulator";
/** What a tab says of a device: how the server last described it. */
export declare function opened(pin: string | null, device: Device | null): OpenDevice;
export declare function topMarkup(icon: IconRenderer): string;
/** What a dot beside a name says: it is there, it is on its way, it failed, it is recorded, or none of these. */
export declare function dotOf(device: Pick<OpenDevice, 'state' | 'recording'>): 'on' | 'going' | 'bad' | 'recorded' | 'off';
export interface TopOptions {
    el: HTMLElement;
    icon: IconRenderer;
    /** Show the device of this tab. */
    onTab(pin: string | null): void;
    /** Close this tab. */
    onUntab(pin: string | null): void;
}
export interface Top {
    /** The devices open here and which of them is shown; as tabs, or as the one's name. */
    paint(devices: readonly OpenDevice[], shown: OpenDevice, tabbed: boolean): void;
    destroy(): void;
}
export declare function createTop({ el, icon, onTab, onUntab }: TopOptions): Top;
