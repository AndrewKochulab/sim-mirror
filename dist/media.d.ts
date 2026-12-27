/**
 * Whether something is so of the system or its screen, now and each time that changes. jsdom and old browsers cannot say:
 * then it is not.
 */
export interface MediaWatch {
    readonly matches: boolean;
    destroy(): void;
}
export declare function watchMedia(query: string, changed: () => void): MediaWatch;
