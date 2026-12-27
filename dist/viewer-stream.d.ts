/**
 * The viewer's connection to a device's screen: a ticket, a hello each way, then frames, events and input.
 *
 * On connecting the server says what it offers -- encodings, its connector and what that can do -- and the viewer
 * answers with what it decodes: H.264 first where this page can (WebCodecs, in a secure page) and it has not failed
 * here before, then JPEG. The server picks and says which. Frames come tagged with their encoding; JSON carries the
 * device's state, what an agent is about to do, and the text read from the screen's pixels.
 *
 * A live device's connection that drops -- a server restart, a network blip -- is tried again by itself a few times
 * (`RECONNECT_MS`) before the viewer asks; a device being restarted is always reconnected to. A device switched off
 * (4403) or stopped (4410), or a server that does not speak this protocol (4400, 4406), is not.
 */
import { type AgentCursorHandle } from './agent-cursor';
import { type Capability, type ClientInput, type Device, type Encoding, type ServerHello, type Size, type Started } from './protocol.generated';
import { type About, type Offers, type Reason, type Words } from './reasons';
import type { FrameObserver, ScreenCanvas } from './screen-canvas';
import { type StatusView } from './status-view';
import { type TextOverlayHandle } from './text-overlay';
import type { SimMirrorTransport } from './transport';
/** How long a dropped connection to a live device waits before each attempt to reconnect by itself. */
export declare const RECONNECT_MS: readonly number[];
/** The server's hello, checked -- or null for anything that is not one this viewer speaks. */
export declare function readServerHello(body: Record<string, unknown>): ServerHello | null;
export interface StreamOptions {
    transport: SimMirrorTransport;
    screen: ScreenCanvas;
    cursor: AgentCursorHandle;
    /** The text read from the screen's pixels, outlined over it. */
    text: TextOverlayHandle;
    status: StatusView;
    canDecodeH264(): boolean;
    /** Whether the viewer still wants a connection: active, and not destroyed. */
    wanted(): boolean;
    /** The screen's shape, for drawing frames in its units. */
    unitsOf(): Size;
    /** The server said how the scope stands and gave a ticket for its screen. */
    onStarted(started: Started): void;
    onHello(hello: ServerHello): void;
    /** Something a host may want to know about changed: the device, the hello, the connection. */
    onChange(): void;
    /** The connection ended, however it ended. */
    onEnd(): void;
    /** The device did not take a person's input, and the server said why. */
    onInputRefused(reason: Reason): void;
    /** Something a person watching should know, while the screen goes on. */
    onNotice(notice: Reason): void;
    /** What can be offered here, for what the view says. */
    can(): Offers;
    /** What is known of the device this view is for while the server has not shown it. */
    known(): About;
    /** Ask which devices there are, which also says what the one this view is for is called. */
    devices(): Promise<readonly unknown[]>;
    /** Told about each picture (`ViewerOptions.frames`). */
    frames?: FrameObserver;
}
export interface ViewerStream {
    readonly device: Device | null;
    readonly hello: ServerHello | null;
    readonly encoding: Encoding | null;
    readonly open: boolean;
    /** Whether the device's connector can do this; nothing is allowed before the server says. */
    allows(capability: Capability): boolean;
    connect(): Promise<void>;
    close(): void;
    /** Start afresh on a person's request: attempts counted from zero, and any socket let go first. */
    restart(): void;
    send(message: ClientInput): boolean;
    cancelReconnect(): void;
    /** Let the device go on a person's request: the socket closed, the device stopped here, and the view saying so. */
    end(words: Words): void;
}
export declare function createViewerStream(options: StreamOptions): ViewerStream;
