import type { Recording, RecordingFile } from '../protocol.generated';
/** A file's size as a person reads it. */
export declare function sizeOf(bytes: number): string;
/** An older server says of nothing what it is: all it lists are films. */
export declare const isPicture: (one: Recording) => boolean;
/** What it was called, or what it is of. */
export declare const titleOf: (one: Recording) => string;
/** Who made it, where that is not simply a person at a viewer. */
export declare const makerOf: (one: Recording) => string | null;
/** When it was made, as somebody would say it. */
export declare function whenOf(one: Recording, now: number): string;
/** What a file is, in a word or two: `MP4`, or `MP4 for a pull request`. */
export declare const kindOf: (one: Recording, file: RecordingFile) => string;
/** How large it is, in pixels where they are known, and to save. */
export declare const measuresOf: (file: RecordingFile) => string;
