import type { IconRenderer } from './icons';
import type { Layers } from './popover';
import type { Device, TouchSetup } from './protocol.generated';
import type { SimMirrorTransport } from './transport';
export type TouchTransport = Required<Pick<SimMirrorTransport, 'touch' | 'setUpTouch'>>;
export interface TouchSetupOptions {
    root: HTMLElement;
    icon: IconRenderer;
    layers: Layers;
    transport: TouchTransport;
    /** Told each time the server says how it stands. */
    onChange(): void;
    /** Say what could not be asked or done. */
    tell(message: string): void;
}
export interface TouchSetupControl {
    /** How touching the device shown stands: `asked` until the server said, null for one it is not asked about. */
    readonly setup: TouchSetup | 'asked' | null;
    /** Ask about this device while it is shown; null for one that needs nothing. */
    follow(device: Device | null): void;
    /** Set it up in a dialog, or see how far it is. */
    open(from: HTMLElement, device: Device): Promise<void>;
    /** Try once more what a person has put right on the device. */
    again(): Promise<void>;
    destroy(): void;
}
export declare function createTouchSetup(options: TouchSetupOptions): TouchSetupControl;
