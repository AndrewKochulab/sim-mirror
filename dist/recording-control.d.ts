import type { SavedFile } from './host';
import type { IconRenderer } from './icons';
import type { Note } from './note';
import { type Layers } from './popover';
import type { Device, RecordingPart } from './protocol.generated';
import { type About, type Offers } from './reasons';
import type { Saved } from './saved';
import type { Toast } from './toast';
import type { RecordingAsk, RecordingFormat, SimMirrorTransport, StoppedRecording } from './transport';
/** The recording calls the control needs, and `recordings`, to be told when one still being rendered is kept. */
export type RecordingTransport = Required<Pick<SimMirrorTransport, 'startRecording' | 'stopRecording'>> & Pick<SimMirrorTransport, 'recordings'>;
/** How Record keeps the next recording. */
export type RecordingSize = 'full' | 'pr' | 'both' | 'gif';
interface Size {
    label: string;
    /** What it keeps, under its label in the menu. */
    detail: string;
    /** What the menu's button shows beside its caret. */
    mark: string;
    format?: RecordingFormat;
    ask: RecordingAsk;
}
/** The sizes the menu offers; a GIF's measures are those of settings nobody changed. */
export declare const SIZES: Record<RecordingSize, Size>;
export interface RecordingControlOptions {
    button: HTMLButtonElement;
    /** Where the time recorded is shown. */
    clock: HTMLElement;
    /** The viewer's root, for the size menu's keys. */
    root: HTMLElement;
    /** The button beside Record that opens the size menu, and the menu's panel. */
    sizeToggle: HTMLButtonElement;
    sizePanel: HTMLElement;
    layers: Layers;
    note: Note;
    toast: Toast;
    saved: Pick<Saved, 'look' | 'changed'>;
    transport: RecordingTransport;
    icon: IconRenderer;
    /** The device recorded, and what can be offered here, for what is said. */
    device(): About | null;
    can(): Offers;
    /** Take the next press on the screen for this, and not for the device; null when it is the device's again. */
    onPick(take: ((at: readonly [number, number]) => void) | null): void;
    /** How large a GIF is and how many pictures a second it has, where the settings can be read. */
    gif?(): Promise<{
        width: number;
        fps: number;
    } | null>;
    /** The part of the screen being recorded, to be marked on it. */
    onPart(part: RecordingPart | null): void;
    /** Told of each film made here, once it is kept. */
    onSaved?(saved: SavedFile): void;
    now?(): number;
}
export interface RecordingControl {
    /** Whether the device can be recorded: the button and its menu are offered only then. With `parts`, only a part of
     * its screen can be. */
    offer(on: boolean, parts: boolean): void;
    /** How the device stands, as the server says: whether it is being recorded, since when and by whom. */
    applyDevice(device: Device | null): void;
    /** Record all of the screen after all. */
    whole(): void;
    /** Look at one that was kept. */
    look(id: string): void;
    destroy(): void;
}
/** Whether what a stop answered is a recording still being rendered, its files not yet kept. An older server's answer
 * never is. */
export declare function stillRendering(recording: StoppedRecording): boolean;
export declare function createRecordingControl(options: RecordingControlOptions): RecordingControl;
export {};
