/** Setting touch up, step by step: what is built or fetched, who signs for it, and how far it is (`touch-setup.ts`). */
import type { DialogContent } from './dialog';
import type { IconRenderer } from './icons';
import type { DeviceKind, TouchSetup } from './protocol.generated';
export interface TouchDialogState {
    setup: TouchSetup;
    device: {
        name: string;
        kind: DeviceKind | null;
    };
    /** It was asked for, and the server has not answered yet. */
    asked: boolean;
    icon: IconRenderer;
    setUp(): void;
}
export declare function touchDialog({ setup, device, asked, icon, setUp }: TouchDialogState): DialogContent;
