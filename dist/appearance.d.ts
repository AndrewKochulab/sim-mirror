/** The setting's path in config.toml, as the settings panel's answers name it. */
export declare const APPEARANCE_PATH = "viewer.appearance";
export interface AppearanceHandle {
    /** What was chosen. An older server says nothing, and the look stays as it was. */
    choose(choice: unknown): void;
    destroy(): void;
}
export declare function createAppearance(el: HTMLElement): AppearanceHandle;
