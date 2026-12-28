import type { IconRenderer } from './icons';
import type { Device, DeviceChoice } from './protocol.generated';
/** What the list is of. */
export declare const DEVICES = "Devices on this Mac";
export declare function pickerMarkup(choices: readonly DeviceChoice[], current: Device | null, icon: IconRenderer): string;
