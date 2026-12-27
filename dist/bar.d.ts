import type { IconName, IconRenderer } from './icons';
import type { Capability, Device, PanelButton } from './protocol.generated';
import type { SimMirrorTransport } from './transport';
/** The device's own buttons the bar offers, in its order, with what each is called. */
export declare const BAR_BUTTONS: ReadonlyArray<[button: PanelButton & IconName, title: string]>;
/** What a hand does through calls of its own, each there only when the transport has it. */
export type HandCalls = Pick<SimMirrorTransport, 'turn' | 'keepPicture'>;
export declare function barMarkup(icon: IconRenderer): string;
/** What the bar has to know to say what is there. */
export interface BarState {
    device: Device | null;
    /** What the device's connector can do; null while the server has not said. */
    capabilities: readonly Capability[] | null;
    narrow: boolean;
    dark: boolean;
    calls: HandCalls;
}
/** The device's buttons it can press now, in the bar or -- in a narrow view -- behind the dots. */
export declare function pressable({ device, capabilities, narrow }: BarState): {
    bar: PanelButton[];
    more: PanelButton[];
};
export interface Bar {
    paint(state: BarState): void;
    destroy(): void;
}
export declare function createBar(el: HTMLElement, icon: IconRenderer): Bar;
