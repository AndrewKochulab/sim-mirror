/**
 * Which devices are open in this view, and which of them it shows.
 *
 * Through a transport that can show any of the scope's devices (`use`), a device picked is opened beside the others and
 * shown in this view alone: the scope's own device and its agents stay where they are. The first one follows the scope's
 * own, unless the view was made for a device of its own. Through any other transport one device is open, the scope's
 * own, and picking another makes that the scope's own (`choose`).
 */
import type { Note } from './note';
import type { Device, DeviceChoice } from './protocol.generated';
import type { StatusView } from './status-view';
import { type OpenDevice } from './top';
import type { SimMirrorTransport } from './transport';
import type { ViewerStream } from './viewer-stream';
export interface OpenDevicesOptions {
    transport: SimMirrorTransport;
    stream: ViewerStream;
    status: StatusView;
    note: Note;
    /** The device this view was made to show instead of the scope's own, by UDID. */
    device?: string | null;
    /** Told when a person picks what this view shows: a device's UDID, or null to follow the scope's own again. */
    onDevice?(udid: string | null): void;
    /** Told when what is open, or which of it is shown, changed. */
    onChange(): void;
}
export interface OpenDevices {
    readonly all: readonly OpenDevice[];
    readonly shown: OpenDevice;
    /** The device shown instead of the scope's own; null while the view follows the scope's own. */
    readonly pinned: string | null;
    /** The scope's own device, as the server last said; null when it did not say. */
    readonly own: string | null;
    /** Whether more than one can be open. */
    readonly many: boolean;
    /** How the device shown stands. */
    stands(device: Device | null): void;
    /** The server said which device is the scope's own; null when it did not. */
    isOwn(udid: string | null): void;
    /** Ask which devices there are. */
    list(): Promise<DeviceChoice[]>;
    pick(udid: string): Promise<void>;
    /** Show the device open as this one: by UDID, or -- with null -- the scope's own. */
    show(pin: string | null): Promise<void>;
    /** Close one of several: the last one stays. */
    close(pin: string | null): void;
    /** Make this device the scope's own: the views following the scope's own come to it, and its agents working on the old
     * one with them. */
    useForProject(udid: string): Promise<void>;
}
export declare function createOpenDevices(options: OpenDevicesOptions): OpenDevices;
