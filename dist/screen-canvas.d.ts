/**
 * A device's screen drawn into a canvas, and a pointer on it turned back into that screen's own coordinates.
 *
 * Frames keep the device's shape inside the stage (`contain`, letterboxed like CSS `object-fit: contain`), so a point
 * in the bars around the screen is outside it. JPEG bytes are decoded off the main thread with `createImageBitmap`
 * where the browser has it, and through an `<img>` where it does not. The newest frame wins: frames that arrive while
 * one is decoding replace whichever was waiting, so a slow machine shows a later screen rather than falling behind.
 * An H.264 picture arrives already decoded (`h264-decoder.ts`).
 *
 * A decoded picture is drawn on the next animation frame, one per frame. Pictures come over a socket in bursts, and
 * two drawn within one display frame were one shown and one thrown away: a 60 fps stream showed 44-51 a second. Now
 * the second waits for the next frame, and only a third waiting drops the oldest (`PAINT_QUEUE_MAX`), so the screen
 * is never more than two frames behind.
 */
import type { Size } from './protocol.generated';
export type Fit = 'stretch' | 'contain';
/** Decoded pictures waiting for a display frame before the oldest is dropped. */
export declare const PAINT_QUEUE_MAX = 2;
/**
 * Told what happens to each picture, for a host measuring how smoothly the screen draws: a piece received, a
 * picture decoded (with how long it took, where known), drawn, or thrown away before it was drawn. Every method is
 * optional, and none is called with anything of the picture itself.
 */
export interface FrameObserver {
    received?(): void;
    decoded?(ms?: number): void;
    drawn?(): void;
    dropped?(count?: number): void;
}
export interface Box {
    left: number;
    top: number;
    width: number;
    height: number;
}
export interface Rect {
    x: number;
    y: number;
    w: number;
    h: number;
}
/** Where a pointer is on the screen: in its units (`x`, `y`), as a share of it (`nx`, `ny`), and whether on it at all. */
export interface FramePoint {
    x: number;
    y: number;
    nx: number;
    ny: number;
    inside: boolean;
}
/** Where content of one shape sits, centred and whole, in a box of another -- `object-fit: contain`. */
export declare function fitRect(box: Size, content: Size): Rect;
/** A pointer's place on a frame drawn into `box`, measured in the frame's own units. */
export declare function framePoint(client: {
    clientX: number;
    clientY: number;
}, box: Box, frame: Size, fit: Fit): FramePoint;
export interface ScreenCanvasOptions {
    fit?: Fit;
    /** Told about each picture; see `FrameObserver`. */
    frames?: FrameObserver;
    /** Told the frame's size in its units after each frame is drawn. */
    onFrame?(frame: Size): void;
}
export interface ScreenCanvas {
    /** The last frame's size in the screen's own units; the canvas's pixels until a frame says otherwise. */
    readonly frame: Size;
    /** Draw a JPEG sent as bytes. `units` is its size in the screen's units, when not its pixels. */
    drawBytes(bytes: ArrayBuffer, units?: Size): void;
    /**
     * Draw a picture already decoded -- an H.264 `VideoFrame` -- `width` by `height` pixels, on the next animation
     * frame. A `VideoFrame` is cloned, so the caller may close its own as soon as this returns.
     */
    drawFrame(source: CanvasImageSource, width: number, height: number, units?: Size): void;
    point(event: {
        clientX: number;
        clientY: number;
    }): FramePoint;
    /** Where the screen is drawn, in the page's CSS pixels: the canvas's box less the bars around the screen. */
    area(): Rect;
    /** The screen's size in its own units: the last frame's, else the canvas's pixels. */
    size(): Size;
    destroy(): void;
}
export declare function createScreenCanvas(canvas: HTMLCanvasElement, options?: ScreenCanvasOptions): ScreenCanvas;
