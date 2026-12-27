export type Places = typeof import('./places');
/** What is said when it does not come. */
export declare const NOT_LOADED = "It could not be loaded. Load the page again.";
export declare function loadPlaces(el: Node): Promise<Places>;
