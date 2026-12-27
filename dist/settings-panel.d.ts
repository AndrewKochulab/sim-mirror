import type { IconRenderer } from './icons';
import { type Layers } from './popover';
import type { SimMirrorTransport } from './transport';
export type SettingsTransport = Required<Pick<SimMirrorTransport, 'settings' | 'changeSettings'>>;
export interface SettingsPanelOptions {
    root: HTMLElement;
    toggle: HTMLElement;
    panel: HTMLElement;
    transport: SettingsTransport;
    layers: Layers;
    icon: IconRenderer;
    /** Say something after the panel closed. */
    tell(message: string): void;
}
export interface SettingsPanel {
    readonly isOpen: boolean;
    /** Open the panel, reading the settings afresh -- from another button that leads here, which then gets focus back -- or
     * close it. */
    toggle(from?: HTMLElement): Promise<void>;
    /** Open the panel at a section -- `real_devices`, say -- or go there when it is open. */
    show(section: string): Promise<void>;
    close(): void;
    destroy(): void;
}
export declare function createSettingsPanel(options: SettingsPanelOptions): SettingsPanel;
