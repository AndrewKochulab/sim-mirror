import type { Foot } from './foot';
import type { HostAction, SavedFile } from './host';
import type { IconRenderer } from './icons';
import { type Layers } from './popover';
import { type Offers, type Reason } from './reasons';
import type { Stage } from './stage';
import { type OpenDevice } from './top';
import type { Device, DeviceChoice, ScopeStatus, ServerHello, SettingsView } from './protocol.generated';
import type { StatusView } from './status-view';
import type { SimMirrorTransport } from './transport';
import type { ViewerInput } from './viewer-input';
import type { ViewerStream } from './viewer-stream';
export type Placement = 'dock' | 'window' | 'page';
export interface ControlsOptions {
    el: HTMLElement;
    /** Where each menu is drawn. */
    menus: Record<'picker' | 'display' | 'where' | 'recordSize' | 'more', HTMLElement>;
    /** The note over the screen. */
    note: HTMLElement;
    /** Where the settings panel is drawn. */
    settingsPanel: HTMLElement;
    transport: SimMirrorTransport;
    stream: ViewerStream;
    status: StatusView;
    input: ViewerInput;
    stage: Stage;
    foot: Foot;
    icon: IconRenderer;
    layers: Layers;
    placement(): Placement;
    /** Whether the view has no room for all of its buttons. */
    narrow(): boolean;
    onPlace?(next: 'dock' | 'window'): void;
    pageHref?: string;
    onClose?(): void;
    /** This page can show the server's film. */
    decodes(): boolean;
    /** The page is SimMirror's own, opened from a terminal. */
    terminal?: boolean;
    /** Show the device again, after nobody looked. */
    onShow(): void;
    /** The device this view shows instead of the scope's own, by UDID, as the view was made; null to follow its own. */
    device?: string | null;
    /** Told when a person picks what this view shows: a device's UDID, or null to follow the scope's own again. */
    onDevice?(udid: string | null): void;
    /** What the page around the view can do. */
    actions?: readonly HostAction[];
    /** Told of each film and picture made here, once it is kept. */
    onSaved?(saved: SavedFile): void;
    /** Told the settings each time they are read or changed here. */
    onSettings(view: SettingsView): void;
}
export interface Controls {
    /** Draw every button again: the view is somewhere else, or has more or less room. */
    paint(): void;
    /** What a start answered of the scope: which device is its own. */
    applyStart(scope: ScopeStatus): void;
    applyHello(hello: ServerHello | null): void;
    /** How the device stands: what it is, whether it is dark, and whether it is being recorded. */
    applyDevice(device: Device | null): void;
    /** Say something over the screen without taking it away: input that did not go. */
    tell(message: string): void;
    /** The server gave a reason while the screen goes on: input the device did not take, what an agent or an app did. */
    hear(reason: Reason): void;
    /** Whether an agent works on the device now. */
    agentActs(on: boolean): void;
    /** What can be offered here. */
    can(): Offers;
    /** The device this view is for, whether it is there or not. */
    readonly shown: OpenDevice;
    /** Ask which devices there are. */
    devices(): Promise<readonly DeviceChoice[]>;
    destroy(): void;
}
export declare function createControls(options: ControlsOptions): Controls;
