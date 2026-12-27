/**
 * An H.264 byte stream, as a screen socket relays it, cut into what a decoder takes.
 *
 * The stream is Annex-B: NAL units, each after a start code, arriving in chunks cut wherever the connector's pipe cut
 * them. WebCodecs decodes one access unit -- one picture -- at a time, so this finds the units across those cuts,
 * groups them into pictures, marks the ones a decoder can start from (an IDR, carried with its parameter sets), and
 * names the codec from the sequence parameter set.
 *
 * A picture is only known to be whole when the next one starts, so each is handed on one frame late: at 30 frames a
 * second, a thirtieth of a second. A stream that follows each picture with an access unit delimiter -- a unit of two
 * bytes, so whole as soon as it arrives -- has each picture handed on at once: a still Android screen sends no next
 * picture to wait for.
 */
export declare const NAL_SLICE = 1;
export declare const NAL_IDR = 5;
export declare const NAL_SPS = 7;
export declare const NAL_AUD = 9;
/** The most a stream may hold without a start code before it is taken to be garbage and dropped. */
export declare const BUFFER_MAX: number;
export interface AccessUnit {
    /** The picture's NAL units, each with its start code: what an `EncodedVideoChunk` takes. */
    data: Uint8Array;
    /** Whether a decoder can start here: the picture is an IDR. */
    key: boolean;
    /** Its sequence parameter set, without the start code, when it carries one. */
    sps: Uint8Array | null;
}
/** Reads a stream chunk by chunk, answering with the pictures each chunk completes. */
export declare class AccessUnitReader {
    private pending;
    private picture;
    private hasSlice;
    push(chunk: Uint8Array): AccessUnit[];
    /** Add one unit to the picture being gathered, answering with the picture it ends, if it ends one. */
    private take;
    private finish;
}
/** The WebCodecs codec string for a sequence parameter set: `avc1.` then its profile, constraints and level. */
export declare function codecString(sps: Uint8Array): string;
/** Whether this page can decode H.264 itself: WebCodecs, which browsers give only to a secure page. */
export declare function canDecodeH264(scope?: {
    VideoDecoder?: unknown;
    EncodedVideoChunk?: unknown;
    isSecureContext?: boolean;
}): boolean;
