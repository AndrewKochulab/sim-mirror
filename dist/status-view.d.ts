import type { IconRenderer } from './icons';
import { type Device, type DeviceState, type ReasonAbout, type ReasonCode } from './protocol.generated';
import { type Offers, type Words } from './reasons';
export declare const STATE_LABELS: Readonly<Record<DeviceState, string>>;
/** A device and, where the server said so, which reason keeps it from being ready. An older server says neither. */
export type Standing = Device & {
    code?: ReasonCode | null;
    about?: ReasonAbout | null;
};
/** Text as a sentence, so another can follow it: ending as it does, or with a full stop. A server's reasons -- a close
 * code's, a device's -- may end either way. */
export declare function sentence(text: string): string;
export interface StatusParts {
    canvas: HTMLCanvasElement;
    /** The stage, which has no device while `blank` is there. */
    stage: HTMLElement;
    /** On the device's screen, in place of its picture. */
    screen: HTMLElement;
    /** On the stage, in place of the device. */
    blank: HTMLElement;
    badge: HTMLElement;
    state: HTMLElement;
    app: HTMLElement;
}
export interface StatusOptions {
    icon: IconRenderer;
    can(): Offers;
}
export interface StatusView {
    /** Whether the mark is the one of a device that is on, also while it cannot be shown. */
    readonly on: boolean;
    /** Say why there is no picture, with a way on, or, given null, show it. */
    say(words: Words | null): void;
    /** A start was asked for, or is under way since `began`. */
    starting(device: Device | null, began?: number): void;
    /** How it stands, in the foot; `label` in place of the state's own. */
    showState(state: DeviceState, label?: string): void;
    applyDevice(device: Standing | null): void;
    /** An agent is using the device, by this title, doing this -- '' when it says nothing more -- and drawn in this colour
     * ('' for the viewer's own, `--sim-mirror-cursor`); null when none is. The pill is that colour too. */
    setAgent(title: string | null, activity?: string, color?: string): void;
    stopBootTimer(): void;
}
/** A device's state from the screen socket, checked -- or null for anything that is not one. */
export declare function readDevice(message: Record<string, unknown>): Standing | null;
export declare function createStatusView(parts: StatusParts, { icon, can }: StatusOptions): StatusView;
