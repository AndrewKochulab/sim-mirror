/**
 * Two fingers on a trackpad, as one finger on a touch screen -- the way a Mac mirrors an iPhone.
 *
 * A scroll over the device's screen puts a finger down where the pointer is and moves it with the content: the
 * finger travels the way the fingers on the trackpad do, as far as the content moved on the page, in both axes. The
 * trackpad's own momentum keeps moving it, and once the wheel has been still for `WHEEL_LIFT_MS` the finger lifts
 * where it stopped -- still, so the device adds no fling of its own to the one the Mac already played. A finger that
 * reaches the screen's edge lifts and is put down again where it started, on the next movement.
 *
 * Nothing goes down until the wheel has moved `WHEEL_START_PT` of the device's points, so a brush of the trackpad is
 * never a tap; that first movement also says which way the finger goes. A swipe to the right that starts within
 * `EDGE_ZONE` of the screen's left edge goes down on the edge itself -- iOS's swipe back -- and lifts for good at the
 * other side. Elsewhere the finger goes down at least `INSET` in from every edge, clear of the swipes the system keeps
 * for itself there.
 */
import type { ClientInput, Size } from './protocol.generated';
import type { Rect } from './screen-canvas';
/** How long the wheel is still before the finger lifts. */
export declare const WHEEL_LIFT_MS = 120;
/** How far, in the device's points, the wheel moves before a finger goes down. */
export declare const WHEEL_START_PT = 12;
/** The share of the screen's width, from its left edge, where a swipe to the right goes back. */
export declare const EDGE_ZONE = 0.1;
/** Where a swipe back goes down: on the left edge. */
export declare const EDGE_X = 0.004;
/** How far from every edge, as a share of the screen, any other finger goes down. */
export declare const INSET = 0.06;
/** How near the edge, as a share of the screen, a moving finger may go before it lifts. */
export declare const TRAVEL_MARGIN = 0.02;
/** A line of a wheel that scrolls by lines, in CSS pixels. */
export declare const LINE_PX = 16;
export interface WheelTouchOptions {
    /** Where the device's screen is drawn, in CSS pixels of the page. */
    area(): Rect;
    /** The device's screen in its own points. */
    points(): Size;
    /** Send a finger's message; false when it went nowhere. */
    send(message: ClientInput): boolean;
    /** The least time between two moves sent. */
    moveMs: number;
    /** A finger going down went nowhere: the screen is not connected. */
    onUnsent?(): void;
}
export interface WheelTouch {
    /** Take a wheel's movement at a share of the screen (`nx`, `ny`); false when it is not one to take -- a finger that
     * is not down yet, from a pointer off the screen. */
    wheel(event: WheelEvent, at: {
        nx: number;
        ny: number;
        inside: boolean;
    }): boolean;
    /** Whether a finger is down, or about to be, for a wheel. */
    readonly active: boolean;
    /** Lift a finger that is down, now: a press on the screen, or a menu over it, comes first. */
    lift(): void;
    /** Forget a finger without lifting it: the connection ended. */
    release(): void;
    destroy(): void;
}
export declare function createWheelTouch(options: WheelTouchOptions): WheelTouch;
