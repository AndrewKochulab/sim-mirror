import type { IconRenderer } from './icons';
import { type Words } from './reasons';
/** What a person put away, by the key it stood under. */
export interface PutAway {
    has(key: string): boolean;
    add(key: string): void;
}
export interface Note {
    say(words: Words): void;
    /** The same for a sentence. */
    sayText(text: string): void;
    /** What is so all the while; null when nothing is. */
    stand(key: string, words: Words | null): void;
    hide(): void;
    destroy(): void;
}
export interface NoteOptions {
    icon: IconRenderer;
    putAway: PutAway;
    /** Told when what stands all the while is put away, or is there again. */
    onStanding?(shown: boolean): void;
}
export declare function createNote(el: HTMLElement, { icon, putAway, onStanding }: NoteOptions): Note;
