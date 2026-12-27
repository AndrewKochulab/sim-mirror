/** Elements made with their class and text in one call, for the parts of the viewer that hold a server's own words: text
 * put into an element is never read as markup. */
export declare function element<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string): HTMLElementTagNameMap[K];
/** A button that does something and submits nothing. */
export declare function pressable(className: string, text?: string): HTMLButtonElement;
/** "1 change", "3 changes". */
export declare const counted: (n: number, one: string, many?: string) => string;
/** The one a key leads to from the one at `at`, along a row that goes round: the arrows, Home and End. */
export declare function along<T>(event: KeyboardEvent, all: readonly T[], at: number): T | undefined;
