import type { IconName, IconRenderer } from './icons';
export interface Told {
    title: string;
    icon?: IconName;
    tone?: 'bad';
    way?: {
        label: string;
        press(): void;
    };
    /** How long it stands, when not as long as others. */
    forMs?: number;
    /** It stands its whole time, and another beside it. */
    stays?: boolean;
}
export interface Toast {
    tell(what: Told): void;
    /** Put away what was said last. What stays, stays. */
    hide(): void;
    destroy(): void;
}
export declare function createToast(root: HTMLElement, icon: IconRenderer): Toast;
