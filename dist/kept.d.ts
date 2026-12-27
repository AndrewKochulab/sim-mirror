/** What is known of a recording wherever it is spoken of; what only the list of them says is beside it (`places/kept-words.ts`). */
import type { Recording, RecordingFile } from './protocol.generated';
/** A duration as minutes and seconds: 0:07, 12:30. */
export declare function elapsed(ms: number): string;
/** Whether a file is the `pr` copy kept beside a recording: `<id>.pr.mp4`, as the server names it. */
export declare const isPrCopy: (recording: Recording, file: RecordingFile) => boolean;
/** How a recording names a person at a viewer. */
export declare const PERSON = "person";
