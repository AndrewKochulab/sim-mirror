/**
 * What is done with a film or a picture that was kept, from the list as from the look at one: save a file, copy a picture,
 * show it in the Finder, delete it with a way back, make a small copy. Each says what became of it. One that went
 * meanwhile -- another page deleted it -- is said to be gone, and the list is read again.
 */
import type { Recording, RecordingFile } from '../protocol.generated';
import type { Toast } from '../toast';
import type { KeptCalls } from '../transport';
export type Offer = 'delete' | 'copy' | 'show';
export interface KeptFilesOptions {
    /** The calls about what is kept; without them only a file can be saved and a picture copied. */
    calls?: KeptCalls;
    file(name: string): Promise<Blob>;
    toast: Toast;
    /** What is kept is not what it was. */
    onChange(): void;
    save?(file: Blob, name: string): void;
}
export interface KeptFiles {
    file(name: string): Promise<Blob>;
    save(file: RecordingFile): Promise<void>;
    /** Put a picture where a paste finds it. */
    copyPicture(one: Recording): Promise<void>;
    show(one: Recording): Promise<void>;
    delete(one: Recording): Promise<void>;
    /** Make the small copy of a film, answering the film with it; null when it could not be made. */
    small(one: Recording): Promise<Recording | null>;
}
export declare function createKeptFiles({ calls, file, toast, onChange, save }: KeptFilesOptions): KeptFiles;
