export interface TicketedSocketOptions {
    /** Mint a ticket; rejects, with a message worth showing, when there is none to have. */
    mint(): Promise<string>;
    /** The socket's URL for a ticket. */
    url(ticket: string): string;
    /** `arraybuffer` for a screen that sends its frames as bytes. */
    binaryType?: BinaryType;
    onOpen?(): void;
    onMessage(event: MessageEvent): void;
    /** The connection ended by itself: not by `close()`, and not by the one quiet retry. */
    onEnd(event: CloseEvent): void;
    /** No ticket could be minted, so nothing was opened. */
    onRefused(error: Error): void;
}
export interface TicketedSocket {
    connect(): Promise<void>;
    close(): void;
    /** Send when open; answers whether it was sent. */
    send(data: string | ArrayBufferLike | ArrayBufferView | Blob): boolean;
    sendJson(message: object): boolean;
    /** Open and able to send. */
    readonly open: boolean;
    /** Connecting or open. */
    readonly live: boolean;
}
export declare function createTicketedSocket(options: TicketedSocketOptions): TicketedSocket;
