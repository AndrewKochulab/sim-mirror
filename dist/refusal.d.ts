import { type About, type Offers, type Words } from './reasons';
/** What a page of SimMirror's own answers for a link that lets nobody in any more. */
export declare const LINK_USED = "link_used";
/** An error's words, when the viewer has its own; null when all there is to say is its message. */
export declare function refusalWords(error: unknown, device: About | null, can: Offers): Words | null;
