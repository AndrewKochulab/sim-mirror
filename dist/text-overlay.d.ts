/**
 * The text a reading of the screen's pixels found, outlined over the screen by the viewer.
 *
 * While a scope's ``perception.ocr_overlay`` is on, the server sends a ``screen_text`` message after each reading of
 * the screen's pixels: every line of text it kept, and the box around it as shares of the screen. Each message replaces
 * the boxes drawn before, and one with no boxes clears them -- the server sends that when the screen is about to
 * change. A box is dashed when the reading was unsure of it, and pointing at one says what it reads and how sure the
 * reading was. Boxes nobody cleared go after the message's `hold_ms`.
 *
 * The boxes are drawn here, over the screen, never into it: a screenshot or a recording of the device does not show
 * them, and a press goes through them to the screen underneath.
 */
import { type ScreenText } from './protocol.generated';
import type { FramePoint, Rect } from './screen-canvas';
/** Below this a box is drawn dashed: the reading was unsure of it. */
export declare const LOW_CONFIDENCE = 0.5;
/** A box this near the top says its text below it, where there is room. */
export declare const CAPTION_FLIP_SHARE = 0.08;
export interface TextOverlayOptions {
    /** Where the device's screen is drawn inside the overlay, in CSS pixels. */
    frameBox(): Rect;
    /** Where a pointer is on the screen, so the box under it can say its text; no captions without it. */
    pointer?: {
        target: HTMLElement;
        at(event: MouseEvent): FramePoint;
    };
}
export interface TextOverlayHandle {
    readonly el: HTMLElement;
    /** How many boxes are drawn now. */
    readonly count: number;
    /** Draw a reading's boxes in place of the last; none clears them. */
    show(text: ScreenText): void;
    clear(): void;
    /** Measure the screen again; done by itself when the overlay changes size. */
    layout(): void;
    destroy(): void;
}
/** A screen_text message from the socket, checked -- boxes past the most a message holds left out -- or null. */
export declare function readScreenText(raw: unknown): ScreenText | null;
export declare function createTextOverlay(overlay: HTMLElement, options: TextOverlayOptions): TextOverlayHandle;
