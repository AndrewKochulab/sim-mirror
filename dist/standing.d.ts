import { type Offers, type Words } from './reasons';
import type { Device, Encoding, ServerHello, TouchSetup } from './protocol.generated';
export interface Facts {
    device: Device | null;
    hello: ServerHello | null;
    encoding: Encoding | null;
    /** This page can show the server's film. */
    decodes: boolean;
    /** How touching it stands: `asked` until the server said, null where it is not asked. */
    touch: TouchSetup | 'asked' | null;
    can: Offers;
}
export interface Standing {
    key: string;
    words: Words;
}
/** Whether how touching it stands is worth asking: a real iPhone nobody can touch, or an Android device without scrcpy. */
export declare function couldBeTouched({ device, hello }: Pick<Facts, 'device' | 'hello'>): boolean;
/** The first of what is so, the most in the way first; null when nothing is. */
export declare function standingOf({ device, hello, encoding, decodes, touch, can }: Facts): Standing | null;
/** Where what would let it be touched is set. */
export declare function sectionOf(device: Pick<Device, 'kind' | 'connection'> | null): string;
