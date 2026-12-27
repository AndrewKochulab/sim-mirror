import type { IconRenderer } from './icons';
import type { Device, DeviceChoice } from './protocol.generated';
export declare function pickerMarkup(choices: readonly DeviceChoice[], current: Device | null, icon: IconRenderer): string;
