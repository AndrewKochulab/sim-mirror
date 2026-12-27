export declare const STYLE_ID = "sim-mirror-styles";
/** The order counts: a later part wins over an earlier one. */
export declare const VIEWER_CSS: string;
/** Put styles where `node` is drawn, once, after those already there. */
export declare function adoptStyles(node: Node, css?: string): void;
