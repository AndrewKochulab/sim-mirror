/**
 * The device as it stands on the stage: its frame, as large as the room lets it be and never larger than it is, or -- made
 * bigger by a person -- larger than the room, which then scrolls. The frame is drawn round the screen and covers nothing
 * of it but the corners a real one of its kind has round.
 */
import type { DeviceKind, Size } from './protocol.generated';
/** What a device looks like from outside. An old iPhone's screen has square corners, and its frame says so. */
export type Shape = 'phone' | 'square-phone' | 'tablet' | 'android' | 'mac';
/** How the view is laid out: with room for everything, as a column beside a page, or on a phone's whole screen. */
export type Room = 'wide' | 'narrow' | 'phone';
export declare function shapeOf(device: {
    kind: DeviceKind | null;
} | null, points: Size): Shape;
/** How large a device is drawn, against its own points: 1 is as large as it is. */
export declare function scaleOf(stage: Size, device: Size, room: Room, bigger: boolean): number;
/** How large a screen a device has that has not said yet: that of the newest of its kind. */
export declare function pointsOf(device: {
    kind: DeviceKind | null;
    name: string;
} | null): Size;
export interface StageOptions {
    stage: HTMLElement;
    /** The frame round the screen. */
    frame: HTMLElement;
    /** What takes room above the device while it is there. */
    note: HTMLElement;
    room(): Room;
    /** Told how large the device is drawn, whenever that changes. */
    onScale(scale: number): void;
}
export interface Stage {
    /** The device shown, and its screen's shape. */
    show(device: {
        kind: DeviceKind | null;
    } | null, points: Size): void;
    readonly bigger: boolean;
    setBigger(on: boolean): void;
    fit(): void;
    destroy(): void;
}
export declare function createStage({ stage, frame, note, room, onScale }: StageOptions): Stage;
