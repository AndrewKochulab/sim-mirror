import type { IconName } from './icons';
import { type Connection, type DeviceKind, type ReasonAbout, type RecordingCapture, type TouchSetup } from './protocol.generated';
/** Something a person can press about it. */
export interface Way {
    label: string;
    /** The one that helps, where there are two. */
    main?: boolean;
    /** What the viewer hears of it: `{ smv: 'start' }` is `data-smv="start"`. */
    data?: Readonly<Record<string, string>>;
    /** Where it goes instead. */
    href?: string;
}
export interface Words {
    title: string;
    more?: string;
    icon: IconName;
    /** It needs a person, or it is broken; neither when absent. */
    tone?: 'need' | 'bad';
    /** What the foot says of the device meanwhile; how it stands, when absent. */
    foot?: string;
    /** The device is connected and on all the same, so its mark stays the one of a device that runs. */
    on?: boolean;
    /** There is no device to draw it on: it is said on the empty stage. */
    blank?: boolean;
    /** What helps at a terminal, to be copied. */
    command?: string;
    /** It can be put away without choosing a way on. */
    closes?: boolean;
    /** The server's own sentence, for whoever wants all of it. */
    full?: string;
    /** Something is under way: a line that fills, or a wheel. */
    going?: 'line' | 'wheel';
    ways: readonly Way[];
}
/** What can be offered where this viewer stands. */
export interface Offers {
    /** The settings can be opened, or changed at once. */
    settings: boolean;
    /** Another device can be picked. */
    pick: boolean;
    /** Another device can be opened beside this one, moving nobody. */
    beside: boolean;
    /** The page is SimMirror's own, so a command at a terminal helps. */
    terminal: boolean;
    /** The page stands on the Mac the devices are on. */
    mac: boolean;
}
export declare const NOTHING_OFFERED: Offers;
export interface About {
    name: string;
    kind: DeviceKind | null;
    connection: Connection | null;
}
export declare const TAKES_LONGER = "The first time takes longer";
export declare const allRight: (label?: string) => Way;
export interface Reason {
    text: string;
    code?: unknown;
    about?: ReasonAbout | null;
}
/** A reason in the viewer's words; null for one it has none for, which is said as the server wrote it. */
export declare function wordsOf({ text, code, about }: Reason, device: About | null, can: Offers): Words | null;
/** What the viewer says of itself: nothing the server gave a reason for. */
export declare const said: {
    /** What another part said in a sentence, over the device. */
    plainly: (text: string) => Words;
    starting: (name: string) => Words;
    /** The connection was lost, or the device: the viewer tries by itself. */
    lost: (why: string) => Words;
    /** The view goes to another device. */
    switching: () => Words;
    failed: (why: string) => Words;
    stopped: (device: About | null) => Words;
    letGo: (device: About | null) => Words;
    hidden: () => Words;
    offline: (can: Offers) => Words;
    linkUsed: (can: Offers) => Words;
    otherProgram: (can: Offers) => Words;
    noDevice: () => Words;
    /** The device is shown and cannot be touched, and why. */
    viewOnly: (why: string, section: string, can: Offers) => Words;
    singlePictures: () => Words;
    /** What should be recorded is chosen on the screen. */
    whatToFilm: () => Words;
    /** A film is kept, and something about it is worth saying. */
    limit: (id: string, minutes: string, can: Offers) => Words;
    stutters: (id: string, capture: RecordingCapture, device: About | null) => Words;
    /** Nothing plays, and what was recorded is there all the same -- `id` names it where the Finder can show it. */
    notMade: (id: string | null, why: string) => Words;
    /** An agent works on a device that a person may be holding. */
    youHold: (device: About | null) => Words;
};
/** How touching a device stands, when it cannot be or is slow; null where there is nothing to say. */
export declare function touchWords(setup: TouchSetup, device: About | null, can: Offers): Words | null;
