import type { IconRenderer } from './icons';
import type { Capability, Device } from './protocol.generated';
export declare function footMarkup(icon: IconRenderer): string;
/** What a device is, in the foot's words: `simulator`, `emulator`, `phone on USB`, `on Wi-Fi`, `Mac app`. */
export declare function whatItIs(device: Pick<Device, 'kind' | 'connection'>): string;
export interface FootState {
    device: Device | null;
    capabilities: readonly Capability[] | null;
    /** The scope's own device, when the server said which. */
    own: string | null;
    narrow: boolean;
}
export interface Foot {
    paint(state: FootState): void;
    /** How large the device is drawn, and whether a person made it larger than the room. */
    scaled(scale: number, bigger: boolean): void;
}
export declare function createFoot(el: HTMLElement): Foot;
