import type { HostAction, SavedFile, Usage } from './host';
import { type IconRenderer } from './icons';
import type { Capability, Device, Encoding, ServerHello } from './protocol.generated';
import { type FrameObserver } from './screen-canvas';
import type { SimMirrorTransport } from './transport';
import { type Placement } from './viewer-controls';
export type { Placement } from './viewer-controls';
export interface ViewerState {
    device: Device | null;
    connector: string | null;
    capabilities: readonly Capability[];
    /** The connector can show the screen but not touch it. */
    viewOnly: boolean;
    connected: boolean;
}
export interface ViewerOptions {
    transport: SimMirrorTransport;
    /** Where the view is shown; `page` when not given. */
    placement?: Placement;
    /** Move the view between a dock and a window; not offered when absent, nor on a page. */
    onPlace?(next: 'dock' | 'window'): void;
    /** Where the view has a page of its own; not offered when absent, nor on that page. */
    pageHref?: string;
    onClose?(): void;
    /** Whether the agent's pointer jumps rather than glides; the system setting when absent. */
    reducedMotion?(): boolean;
    /** Whether this page can decode H.264 itself; WebCodecs in a secure page when absent. */
    canDecodeH264?(): boolean;
    /** Draws the viewer's icons; Lucide's, inline, when absent. The agent's pointer is SimMirror's own drawing. */
    icon?: IconRenderer;
    /** Told whenever the device, what the server offers, or the connection changes. */
    onState?(state: ViewerState): void;
    /**
     * Told about each picture of the screen -- received, decoded, drawn, or thrown away before it was drawn -- for a
     * host measuring how smoothly it draws. Nothing of the picture itself is passed.
     */
    frames?: FrameObserver;
    /** Show this one of the scope's devices, by UDID, instead of its own -- a view of its own device, told to the
     * transport (`use`) -- and come back to it after a restart. Absent, or through a transport that cannot show one, the
     * view follows the scope's own device. */
    device?: string | null;
    /** Told when a person picks what this view shows: a device's UDID, or null to follow the scope's own again -- for a
     * page to keep it in its address. */
    onDevice?(udid: string | null): void;
    /** `host` for a page that says itself who uses the device: the viewer leaves its own line about it out. */
    usage?: Usage;
    /** What the page can do besides, behind the dots of the device and of each film and picture kept. */
    actions?: readonly HostAction[];
    /** Told of each film and picture made in this view, once it is kept. */
    onSaved?(saved: SavedFile): void;
    /** The page is SimMirror's own, opened from a terminal: what helps there is said as its command. */
    terminal?: boolean;
}
export interface ViewHandle {
    readonly el: HTMLElement;
    readonly device: Device | null;
    readonly hello: ServerHello | null;
    /** How frames come on this connection, once the server has said. */
    readonly encoding: Encoding | null;
    connected(): boolean;
    /** Connect while active; let the device's screen go while not. */
    setActive(on: boolean): void;
    setPlacement(placement: Placement): void;
    focus(): void;
    destroy(): void;
}
export declare function createViewer(host: HTMLElement | ShadowRoot, options: ViewerOptions): ViewHandle;
