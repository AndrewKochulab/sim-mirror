import type { IconRenderer } from './icons';
import type { SettingEntry, SettingValue } from './protocol.generated';
/** What a button offers to pick from. */
export interface Choices {
    title: string;
    rows: ReadonlyArray<{
        label: string;
        detail?: string;
        checked?: boolean;
        pick(): void;
    }>;
}
export interface Field {
    readonly el: HTMLElement;
    readonly entry: SettingEntry;
    /** Show the server's problem with this setting, or clear it. */
    setError(message: string | null): void;
    /** Put focus where its value is changed. */
    focus(): void;
}
export interface FieldOptions {
    /** Whether the asker may change settings at all. */
    editable: boolean;
    /** What it holds now: the server's value, or one changed here and not saved. */
    value: SettingValue;
    icon: IconRenderer;
    /** Told each value it is given. */
    onInput(value: SettingValue): void;
    /** Put the setting back to what the layer below says. */
    onReset(): void;
    /** Open a menu at a button. */
    choose(button: HTMLElement, choices: Choices): void;
}
/** When a change takes effect, when that is not at once. */
export declare const EFFECTS: Readonly<Record<SettingEntry['effect'], string>>;
export declare const same: (one: SettingValue, other: SettingValue) => boolean;
/** What a setting is called: its plain words, or its name from an older server. */
export declare const nameOf: (entry: SettingEntry) => string;
/** How far one press of less or more goes: a large range is not walked one by one. */
export declare function stepOf(low: number, high: number): number;
export declare function renderField(entry: SettingEntry, options: FieldOptions): Field;
