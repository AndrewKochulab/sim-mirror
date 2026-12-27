import type { FrameObserver } from './screen-canvas';
/** The most pictures left waiting for the decoder before it skips to the next key frame. */
export declare const DECODE_QUEUE_MAX = 4;
export interface H264SinkOptions {
    /** Draw one decoded picture. It is closed afterwards; keep nothing of it. */
    draw(frame: VideoFrame): void;
    /** The decoder gave up. Called once; the sink takes no more after it. */
    onError(error: Error): void;
    /** Frames a second the stream runs at, for the pictures' timestamps. */
    fps?: number;
    /** Told about each picture: received, decoded (and how long it took), or skipped to the next key frame. */
    frames?: FrameObserver;
}
export interface H264Sink {
    push(bytes: Uint8Array): void;
    close(): void;
}
export declare function createH264Sink(options: H264SinkOptions): H264Sink;
