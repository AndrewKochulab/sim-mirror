/**
 * What a person's hand does on the screen, drawn where it does it: a ring where it pressed, a trail where it swept up or
 * down, two rings where two fingers pinched. It is drawn from what is sent to the device, so nothing is shown that did
 * not go there, and it says nothing the device's own screen does not show a moment later.
 */
import type { ClientInput } from './protocol.generated';
export interface Hand {
    sent(message: ClientInput): void;
    destroy(): void;
}
/** `over` lies exactly over the device's screen. */
export declare function createHand(over: HTMLElement): Hand;
