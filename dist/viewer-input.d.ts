/**
 * What a person does to the screen, sent as the protocol's input messages -- and nothing else.
 *
 * A finger's touches as shares of the screen, a named key, text: never an install, a launch or an address. Each is
 * sent only when the device's connector takes it, so a view-only mirror sends nothing. Moves and scrolls go at
 * most one every `MOVE_MS` -- timed, not painted, so a page whose window is hidden still sends them -- and a move still
 * waiting goes before the finger lifts. Typing goes in bursts, each one becoming a paste on the device, so a word is
 * one message, not five. Cmd/Ctrl+V is left to the browser, whose `paste` event is the only way to read the clipboard.
 *
 * Two fingers scrolling on a trackpad, or a mouse's wheel, are a finger dragged on a touch screen (`wheel-touch.ts`):
 * it scrolls either way, follows the trackpad's momentum, and goes back from the left edge. A macOS app takes the
 * wheel as a wheel. A pinch -- ctrl and the wheel in Chromium and Firefox, a gesture in Safari -- is two fingers
 * pinching around the pointer (`pinch-touch.ts`) on a device that takes two at once (`input_multitouch`), and is kept
 * from zooming the page over the screen; on any other the viewer says it cannot pinch, and sends nothing. Only a wheel
 * over the screen, or one that keeps fingers moving there, is taken from the page; anywhere else the page scrolls.
 *
 * While a menu is open over the screen (`blocked`) nothing is sent: a key typed there, or the press that closes the
 * menu, is meant for the menu.
 */
import { type Capability, type ClientInput, type KeyName } from './protocol.generated';
import type { ScreenCanvas } from './screen-canvas';
/** The keys that reach the device by name, from `KeyboardEvent.key` to what the protocol calls them. */
export declare const KEY_MAP: Readonly<Record<string, KeyName>>;
export declare const TYPE_SETTLE_MS = 120;
/** The least time between two moves, or two scrolls, sent: about a frame at 60 Hz. */
export declare const MOVE_MS = 16;
export interface InputOptions {
    canvas: HTMLCanvasElement;
    screen: ScreenCanvas;
    send(message: ClientInput): boolean;
    allows(capability: Capability): boolean;
    /** Whether something open over the screen holds its input back. */
    blocked(): boolean;
    /** A touch, a key or text went nowhere: the screen is not connected. */
    onUnsent?(): void;
    /** Something a person did that this device cannot take, said once. */
    onRefused?(message: string): void;
}
/** What a pinch on a device that takes one finger at a time says. */
export declare const NO_PINCH: string;
export interface ViewerInput {
    /** Send what was typed but not sent yet. */
    flushTyped(): void;
    /** The connection ended: no finger is down any more. */
    releaseFinger(): void;
    /** Take the next press on the screen for this, at a share of it, and send nothing of it; null to send presses again. */
    takeNext(take: ((at: readonly [number, number]) => void) | null): void;
    destroy(): void;
}
export declare function attachInput({ canvas, screen, send, allows, blocked, onUnsent, onRefused }: InputOptions): ViewerInput;
