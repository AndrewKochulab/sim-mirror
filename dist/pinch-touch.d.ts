/**
 * A pinch, as two fingers pinching the device's screen: of a trackpad, or of two fingers on a phone or an iPad.
 *
 * Safari says a pinch with gesture events, whose scale is how far the fingers have spread since it began; Chromium and
 * Firefox send it as a wheel with ctrl held, each step zooming by `exp(-deltaY / 100)`. Either way two fingers go down
 * either side of the pointer, side by side and `PINCH_SPREAD` of the screen's narrower side apart, and move apart or
 * together as the scale changes -- one `multi_touch` message a move, at most one every `moveMs`. They lift where they
 * are when Safari's gesture ends, or once the wheel has been still for `WHEEL_LIFT_MS`.
 *
 * Two fingers on a touch screen go where they are: each has its place, and they are moved as they move.
 *
 * A trackpad's fingers stay on the screen: the pointer's place is kept `INSET` from every edge, and the fingers `EDGE` from its
 * sides and never nearer each other than `NEAREST_PT`. Two fingers go only to a device that takes them
 * (`input_multitouch`); on any other, the pinch is refused once -- `onRefused` -- and sends nothing.
 */
import type { ClientInput, Size } from './protocol.generated';
import type { Rect } from './screen-canvas';
/** How far apart the fingers go down, as a share of the screen's narrower side. */
export declare const PINCH_SPREAD = 0.25;
/** How near the fingers come to the screen's sides, as a share of its width. */
export declare const EDGE = 0.04;
/** The nearest the fingers come to each other, in the device's points. */
export declare const NEAREST_PT = 20;
/** How far a wheel's step zooms: by `exp(-deltaY / WHEEL_ZOOM)`, as browsers zoom a page by it. */
export declare const WHEEL_ZOOM = 100;
export interface PinchTouchOptions {
    /** Where the device's screen is drawn, in CSS pixels of the page. */
    area(): Rect;
    /** The device's screen in its own points. */
    points(): Size;
    /** Send the fingers' message; false when it went nowhere. */
    send(message: ClientInput): boolean;
    /** Whether the device takes two fingers at once. */
    can(): boolean;
    /** The least time between two moves sent. */
    moveMs: number;
    /** The fingers going down went nowhere: the screen is not connected. */
    onUnsent?(): void;
    /** A pinch the device cannot take: said once a pinch. */
    onRefused?(): void;
}
export type At = {
    nx: number;
    ny: number;
};
/** Where two fingers are, as shares of the screen. */
export type Two = readonly [At, At];
export interface PinchTouch {
    /** Safari's gesture began at a share of the screen. */
    start(at: At): void;
    /** Two fingers of a touch screen went down here. */
    put(at: Two): void;
    /** The two are here now. */
    spread(at: Two): void;
    /** Safari's gesture is at `scale` times the spread it began with. */
    scale(scale: number): void;
    /** Safari's gesture ended, or a finger of a touch screen lifted. */
    end(): void;
    /** Take a ctrl+wheel at a share of the screen; false when it is not one to take: off the screen, with no pinch under way. */
    wheel(event: WheelEvent, at: At & {
        inside: boolean;
    }): boolean;
    /** Whether a pinch is under way, or refused until it ends. */
    readonly active: boolean;
    /** Lift the fingers now: a press on the screen, or a menu over it, comes first. */
    lift(): void;
    /** Forget the fingers without lifting them: the connection ended. */
    release(): void;
    destroy(): void;
}
export declare function createPinchTouch(options: PinchTouchOptions): PinchTouch;
