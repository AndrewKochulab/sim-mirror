/**
 * Where an agent is acting on a device's screen, drawn over it by the viewer.
 *
 * Never the Mac's own pointer: a person keeps using the machine while an agent works, so what an agent does is shown
 * here, over the screen, and nowhere else. The server announces each gesture before it plays it (an ``agent`` event
 * with phase ``intent``), waiting `lead_ms` while someone watches, so the pointer glides to where a tap will land and
 * the tap lands under it. Then:
 *
 * * a **tap** ripples where it lands, a **long press** fills a ring there for as long as it holds;
 * * a **swipe** or **drag** leaves its path as a trail, and the pointer follows it.
 *
 * **What the agent is doing is said, briefly**: the server's ``activity`` -- Tapping “Add”, Typing…, Reading the screen,
 * Building -- is the pointer's label, and `onActive` hands it on with the agent's name for the viewer's pill. A server
 * that says none is shown its name.
 *
 * ``done`` says whether it worked; a failure shakes the pointer. With reduced motion the pointer jumps instead of gliding,
 * and a ring fades where it is without growing.
 *
 * **Between actions it stays, and thinks.** Once a gesture is done the pointer rests where it landed, barely dimmed.
 * When the agent's call has ended and `THINK_AFTER_MS` pass with nothing new, its label says "Thinking…": the agent is
 * deciding what to do next, which commonly takes 5 to 15 seconds, longer at a higher effort.
 *
 * **It parks only after a real break.** With no agent event at all for the event's `park_after_ms`
 * (``agent.cursor_park_after_s``, 30 seconds unless the scope says otherwise) -- and never while a call is still running
 * -- the pointer glides to the screen's bottom-right corner, dimmed and smaller, labelled "Idle", and the next gesture
 * brings it back from there. Any event counts: a look at the screen keeps the pointer where it is, as an action does.
 *
 * **Its label never flickers.** A label stays at least `LABEL_MIN_MS` before the next replaces it -- the latest one
 * waiting, the ones between skipped -- so a fast batch of steps reads as steps, not a blur.
 *
 * **The pointer stays while the agent works.** Once a gesture is done it rests, dimmed, where it landed, for the
 * event's `linger_ms` (``agent.cursor_linger_s``) after the agent's last event. A tool call says the agent is
 * ``working`` when it starts and every `WORKING_EVERY_S` while it runs -- a build, a test run -- and that it has ended
 * when it ends, so the pointer stays through the agent's whole run, however short its linger, and leaves once it goes
 * quiet. An agent counts as using the device for as long, and never for less than `activeMs`. The pointer is drawn here, over the screen, never into it: a screenshot
 * or a recording of the device does not show it.
 */
import { type AgentEvent } from './protocol.generated';
import type { Rect } from './screen-canvas';
export interface AgentCursorOptions {
    /** Where the device's screen is drawn inside the overlay, in CSS pixels. */
    frameBox(): Rect;
    /** Whether to jump rather than glide; the person's system setting when not given. */
    reducedMotion?(): boolean;
    /** The least time an agent counts as using the device, and the pointer stays, after its last event. */
    activeMs?: number;
    /** Told when an agent starts or stops using the device, what it is called, what it is doing now -- '' when it says
     * nothing more -- and the colour it is drawn in ('' for the viewer's own), again whenever any of that changes, so
     * whatever names the agent can match its pointer. */
    onActive?(active: boolean, title: string | null, activity: string, color: string): void;
}
export interface AgentCursorHandle {
    readonly el: HTMLElement;
    readonly active: boolean;
    handle(event: AgentEvent): void;
    destroy(): void;
}
export declare const ACTIVE_MS = 5000;
export declare const RIPPLE_MS = 600;
export declare const FAILED_MS = 900;
/** How quickly the pointer dims to rest, or wakes. */
export declare const REST_MS = 300;
/** How long a call that is still running holds the pointer: past its next beat, with room for one to be late. */
export declare const ONGOING_MS: number;
/** The longest glide: a lead longer than this is spent waiting under the target, not travelling to it. */
export declare const GLIDE_MAX_MS = 400;
/** How long after the agent's last event an idle pointer goes to the corner when the server does not say -- the
 * default of ``agent.cursor_park_after_s`` -- and how long it takes to get there. */
export declare const PARK_AFTER_MS = 30000;
export declare const PARK_GLIDE_MS = 600;
/** How long after a call ends, with nothing new, the label says the agent is thinking. */
export declare const THINK_AFTER_MS = 3000;
export declare const THINKING_LABEL = "Thinking\u2026";
/** The least time a label is shown before another replaces it. */
export declare const LABEL_MIN_MS = 400;
/** How far in from the screen's bottom-right corner a parked pointer waits, in CSS pixels. */
export declare const PARK_INSET = 32;
/** A pointer this close to the screen's right edge has its label on its left, where it fits. */
export declare const FLIP_WITHIN = 150;
export declare const IDLE_LABEL = "Idle";
/** How long the pointer presses down as a tap lands. */
export declare const PRESS_MS = 160;
/** The pointer's shape: a rounded arrow whose tip is at (4, 4) of a 24-pixel box, drawn by SimMirror rather than taken
 * from an icon set, so every host shows the same pointer. */
export declare const POINTER_PATH = "M5.2 4.1 20.1 10.2Q21.3 10.8 20.1 11.3L13.6 13.6 11.3 20.1Q10.8 21.3 10.2 20.1L4.1 5.2Q3.7 3.7 5.2 4.1Z";
/** The pointer, its fill a gradient of the accent colour: its own gradient id, so two viewers on a page never share
 * one. */
export declare function pointerSvg(): string;
/** The minimum contrast white text keeps on the pointer's label -- WCAG's for bold text -- before near-black is used
 * instead. White on a system blue or a violet reads as people expect; on a yellow or a light green, it does not. */
export declare const WHITE_TEXT_CONTRAST = 3;
/** The text colour for a pointer of colour `hex` (``#rrggbb``): white, unless it would have less than
 * `WHITE_TEXT_CONTRAST` against it as WCAG measures it, and then near-black. */
export declare function textOn(hex: string): string;
/** An agent event from the screen socket, checked -- or null for anything that is not one. */
export declare function readAgentEvent(raw: unknown): AgentEvent | null;
export declare function createAgentCursor(overlay: HTMLElement, options: AgentCursorOptions): AgentCursorHandle;
