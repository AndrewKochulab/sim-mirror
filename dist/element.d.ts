/**
 * `<sim-mirror>`: the viewer as a custom element, for a page that would rather write markup than script.
 *
 *     <sim-mirror server="http://127.0.0.1:7466" scope="demo" token="…" placement="page"></sim-mirror>
 *
 * `device` names one of the scope's devices, by UDID, to show instead of its own; without it the element follows the
 * scope's own device. A person's Show in this tab and Follow the project set and remove it, and say so with a
 * `sim-mirror:device` event.
 *
 * It draws in an open shadow root with its own styles, themed by `--sim-mirror-*` custom properties and styled further
 * through `::part(bar)`, `::part(stage)` and `::part(screen)`. `token` is a viewer token -- what an embed ticket is
 * spent for -- or absent where the page's own cookie or origin lets it in; a host with its own API client sets the
 * `transport` property instead. `usage="host"` leaves out who uses the device, for a page that says it in its own words,
 * and the `actions` property brings what the page can do besides. It tells the page what happens with `sim-mirror:state`, `sim-mirror:place`,
 * `sim-mirror:device`, `sim-mirror:saved` and `sim-mirror:close` events.
 */
import type { HostAction } from './host';
import type { SimMirrorTransport } from './transport';
import { type ViewHandle } from './viewer';
export declare const ELEMENT_NAME = "sim-mirror";
export declare class SimMirrorElement extends HTMLElement {
    #private;
    static readonly observedAttributes: string[];
    constructor();
    get view(): ViewHandle | null;
    get transport(): SimMirrorTransport | null;
    set transport(value: SimMirrorTransport | null);
    /** What the page can do besides, behind the dots of the device and of each film and picture kept. */
    get actions(): readonly HostAction[];
    set actions(value: readonly HostAction[]);
    connectedCallback(): void;
    disconnectedCallback(): void;
    attributeChangedCallback(name: string, previous: string | null, value: string | null): void;
}
/** Define `<sim-mirror>` -- or another name -- once; a name already taken is left alone. */
export declare function defineSimMirrorElement(name?: string, registry?: CustomElementRegistry): void;
