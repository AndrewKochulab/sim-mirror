/**
 * What a device is, as the viewer says it: a simulator, an Android emulator, or a real device -- an iPhone or iPad, or
 * an Android phone. A real device is never started or shut down by SimMirror, only shown and let go; a simulator and an
 * emulator run on this Mac, and are.
 */
import type { Connection, Device, DeviceKind, PanelButton } from './protocol.generated';
interface Described {
    kind: DeviceKind | null;
    connection: Connection | null;
}
/** The buttons a device can press when its server does not say: Home and Lock, as the toolbar always had. */
export declare const DEFAULT_BUTTONS: readonly PanelButton[];
/** Whether a device is a real one, in a person's hand: an iPhone or iPad, or an Android phone. */
export declare function isReal(device: Described | null | undefined): boolean;
/** How the viewer calls a device in a sentence: "the simulator", "the emulator", "the device". */
export declare function deviceNoun(device: Described | null | undefined): 'simulator' | 'emulator' | 'device' | 'app';
/** How a real device reaches this Mac, as a person reads it. */
export declare function connectionLabel(connection: Connection | null): string;
/** The buttons a device can press now: what its server says, else Home and Lock. */
export declare function buttonsOf(device: Device | null | undefined): readonly PanelButton[];
export {};
