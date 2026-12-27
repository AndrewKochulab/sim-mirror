/**
 * The viewer's icons: Lucide's (ISC; see THIRD_PARTY_LICENSES.md), inlined as SVG, so the viewer loads nothing from a
 * CDN and draws inside a shadow root. A host that draws icons its own way passes `icon` to `createViewer`.
 */
export type IconName = 'home' | 'lock' | 'moon' | 'sun' | 'devices' | 'undock' | 'dock' | 'page' | 'power' | 'close' | 'pointer' | 'settings' | 'record' | 'square' | 'contrast' | 'back' | 'app_switch' | 'volume_up' | 'volume_down' | 'tablet' | 'window' | 'rotate' | 'camera' | 'place' | 'more' | 'down' | 'plus' | 'check' | 'refresh' | 'paste' | 'clock' | 'text_size' | 'route' | 'off' | 'devices_all' | 'done' | 'failed' | 'laptop' | 'eye' | 'bot' | 'search' | 'terminal' | 'globe' | 'sliders' | 'choose' | 'minus' | 'copy' | 'dot' | 'ask' | 'hand' | 'shield' | 'users' | 'link' | 'box' | 'pencil' | 'video' | 'play' | 'pause' | 'save' | 'folder' | 'trash' | 'scan';
/** Draws an icon as markup. */
export type IconRenderer = (name: IconName) => string;
export declare const ICON_NAMES: IconName[];
/** An icon as Lucide's own SVG: 24 units square, stroked in the current colour. */
export declare function lucideSvg(name: IconName): string;
