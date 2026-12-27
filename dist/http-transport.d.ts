import type { SimMirrorTransport } from './transport';
export declare const SCOPES_PREFIX = "/api/v1/scopes";
export interface HttpTransportOptions {
    /** The server, such as `http://127.0.0.1:7466`; the page's own origin when empty. */
    baseUrl?: string;
    scope: string;
    /** The bearer token for each request, or none. */
    token?: () => string | null | Promise<string | null>;
    /** Where the scope routes are mounted; `/api/v1/scopes` on the daemon. */
    prefix?: string;
    fetch?: typeof fetch;
    /** The page's origin, for a relative `baseUrl`; `window.location` when not given. */
    origin?: string;
    /** Offer the scope's settings, where the server mounts its settings routes; false when absent. */
    settings?: boolean;
    /** The one of the scope's devices to show, by UDID, instead of its own -- until `use` says otherwise. */
    device?: string | null;
}
export declare class TransportError extends Error {
    readonly status: number;
    readonly body: unknown;
    /** What the server answered with, for a caller that reads more than the message. */
    constructor(message: string, status: number, body?: unknown);
}
export declare function createHttpTransport(options: HttpTransportOptions): SimMirrorTransport;
