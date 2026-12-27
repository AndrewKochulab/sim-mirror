export declare const PROTOCOL_VERSION = 1;
export declare const TAG_JPEG = 1;
export declare const TAG_H264 = 2;
export declare const MESSAGE_MAX_BYTES = 4096;
export declare const TEXT_MAX_CHARS = 2000;
export declare const SCROLL_MAX_PT = 600;
export declare const TICKET_TTL_S = 60;
export declare const HELLO_TIMEOUT_S = 10;
export declare const WORKING_EVERY_S = 10;
export declare const SCREEN_TEXT_MAX_BOXES = 200;
export declare const INPUT_REFUSED_EVERY_MS = 1000;
export declare const CLOSE_BAD_GATEWAY = 1014;
export declare const CLOSE_BAD_MESSAGE = 4400;
export declare const CLOSE_UNAUTHORIZED = 4401;
export declare const CLOSE_FORBIDDEN = 4403;
export declare const CLOSE_UNSUPPORTED = 4406;
export declare const CLOSE_STOPPED = 4410;
export declare const CLOSE_RESTARTING = 4412;
export declare const TOUCH_PHASES: readonly ["down", "move", "up", "cancel"];
export type TouchPhase = (typeof TOUCH_PHASES)[number];
export declare const PANEL_BUTTONS: readonly ["home", "lock", "side", "siri", "back", "app_switch", "volume_up", "volume_down"];
export type PanelButton = (typeof PANEL_BUTTONS)[number];
export declare const KEY_NAMES: readonly ["return", "escape", "delete", "tab", "space", "right", "left", "down", "up"];
export type KeyName = (typeof KEY_NAMES)[number];
export declare const APPEARANCES: readonly ["light", "dark"];
export type Appearance = (typeof APPEARANCES)[number];
export declare const CAPABILITIES: readonly ["lifecycle", "device_list", "appearance", "open_url", "app_install", "app_launch", "logs", "screenshot", "stream_jpeg", "stream_h264", "input_touch", "input_pointer", "input_button", "input_key", "input_text", "element_tree", "build_preview", "record", "status_bar", "location", "accessibility", "rotate", "input_multitouch", "apps", "state", "checks"];
export type Capability = (typeof CAPABILITIES)[number];
export declare const DEVICE_KINDS: readonly ["simulator", "physical", "android", "mac"];
export type DeviceKind = (typeof DEVICE_KINDS)[number];
export declare const CONNECTIONS: readonly ["usb", "network"];
export type Connection = (typeof CONNECTIONS)[number];
export declare const ENCODINGS: readonly ["jpeg", "h264"];
export type Encoding = (typeof ENCODINGS)[number];
export declare const VIEWER_APPEARANCES: readonly ["auto", "dark", "light"];
export type ViewerAppearance = (typeof VIEWER_APPEARANCES)[number];
export declare const ENCODING_SETTINGS: readonly ["auto", "jpeg", "h264"];
export type EncodingSetting = (typeof ENCODING_SETTINGS)[number];
export declare const DEVICE_STATES: readonly ["booting", "ready", "stalled", "failed", "stopped"];
export type DeviceState = (typeof DEVICE_STATES)[number];
export declare const TOKEN_KINDS: readonly ["agent", "viewer", "admin", "host"];
export type TokenKind = (typeof TOKEN_KINDS)[number];
export declare const SESSION_KINDS: readonly ["viewer", "embed", "settings"];
export type SessionKind = (typeof SESSION_KINDS)[number];
export declare const TOUCH_SETUP_STATES: readonly ["not_needed", "off", "ready", "needs_team", "offer", "building", "starting", "failed"];
export type TouchSetupState = (typeof TOUCH_SETUP_STATES)[number];
export declare const TEAM_SOURCES: readonly ["project", "setting", "mac"];
export type TeamSource = (typeof TEAM_SOURCES)[number];
export declare const SETTING_EFFECTS: readonly ["live", "next_connection", "next_device", "restart"];
export type SettingEffect = (typeof SETTING_EFFECTS)[number];
export declare const SETTING_REACHES: readonly ["scope", "global"];
export type SettingReach = (typeof SETTING_REACHES)[number];
export declare const SETTING_LAYERS: readonly ["default", "file", "scope", "environment", "command_line"];
export type SettingLayer = (typeof SETTING_LAYERS)[number];
export declare const SETTINGS_ACCESS: readonly ["read", "write", "write_sensitive"];
export type SettingsAccess = (typeof SETTINGS_ACCESS)[number];
export declare const SETTINGS_TARGETS: readonly ["scope", "all"];
export type SettingsTarget = (typeof SETTINGS_TARGETS)[number];
export declare const REASON_CODES: readonly ["locked", "untrusted", "developer_mode_off", "allow_debugging", "incomplete_system", "unplugged", "in_use", "too_many", "switched_off", "shut_down_elsewhere", "no_desktop", "no_xcode", "unchosen", "first_time", "wireless", "camera_denied", "trust_developer", "ui_automation_off", "helper_version", "presses_lost", "one_finger", "text_refused", "app_crashed", "app_hangs", "app_not_installed", "agent_waits", "agent_moved"];
export type ReasonCode = (typeof REASON_CODES)[number];
export type Share = number;
export type Point = [Share, Share];
export interface Gesture {
    kind: string;
    duration_ms: number;
    points: Point[];
}
export interface AgentIntent {
    type: 'agent';
    id: string;
    phase: 'intent';
    agent: Agent;
    pointer: boolean;
    label: string;
    caption: string;
    park_after_ms: number;
    color: string;
    activity: string;
    lead_ms: number;
    linger_ms: number;
    gesture: Gesture;
}
export interface AgentDone {
    type: 'agent';
    id: string;
    phase: 'done';
    ok: boolean;
}
export interface AgentWorking {
    type: 'agent';
    id: string;
    phase: 'working';
    agent: Agent;
    ongoing: boolean;
    linger_ms: number;
    park_after_ms: number;
    color: string;
    activity: string;
}
export type AgentEvent = AgentIntent | AgentDone | AgentWorking;
export interface TouchInput {
    type: 'touch';
    phase: TouchPhase;
    nx: Share;
    ny: Share;
}
export interface ScrollInput {
    type: 'scroll';
    nx: Share;
    ny: Share;
    dy: number;
}
export interface ButtonInput {
    type: 'button';
    name: PanelButton;
}
export interface KeyInput {
    type: 'key';
    name: KeyName;
}
export interface TextInput {
    type: 'text';
    text: string;
}
export interface AppearanceInput {
    type: 'appearance';
    mode: Appearance;
}
export interface PointerInput {
    type: 'pointer';
    action: 'secondary' | 'hover';
    nx: Share;
    ny: Share;
}
export interface ChordInput {
    type: 'chord';
    chord: string;
}
export interface WheelInput {
    type: 'wheel';
    nx: Share;
    ny: Share;
    dy: number;
    dx: number;
}
export interface Finger {
    nx: Share;
    ny: Share;
}
export interface MultiTouchInput {
    type: 'multi_touch';
    phase: TouchPhase;
    fingers: Finger[];
}
export type ClientInput = TouchInput | ScrollInput | ButtonInput | KeyInput | TextInput | AppearanceInput | PointerInput | ChordInput | WheelInput | MultiTouchInput;
export interface Size {
    w: number;
    h: number;
}
export interface Screen {
    points: Size;
    pixels: Size;
    scale: number;
}
export interface Device {
    udid: string;
    name: string;
    runtime: string;
    state: DeviceState;
    reason: string | null;
    since_ms: number;
    viewers: number;
    busy: string | null;
    created: boolean;
    booted_by_us: boolean;
    screen: Screen | null;
    app_hierarchy: AppHierarchy | null;
    kind: DeviceKind;
    connection: Connection | null;
    buttons: PanelButton[];
    recording: RecordingState | null;
    appearance: Appearance | null;
}
export interface RecordingPart {
    x: number;
    y: number;
    width: number;
    height: number;
}
export interface RecordingState {
    id: string;
    since_ms: number;
    by: string;
    max_ms: number;
    part: RecordingPart | null;
}
export interface AppHierarchy {
    name: string;
    bundle_id: string;
    sdk_version: string;
}
export interface Agent {
    key: string;
    title: string;
}
export interface ServerHello {
    type: 'hello';
    v: 1;
    server: string;
    encodings: Encoding[];
    connector: string;
    capabilities: Capability[];
    fallback_reason: string | null;
    fallback_code: ReasonCode | null;
}
export interface ClientHello {
    type: 'hello';
    v: 1;
    encodings: Encoding[];
}
export type Hello = ServerHello | ClientHello;
export interface CaptureView {
    label: string;
    parent: number | null;
    x: number;
    y: number;
    w: number;
    h: number;
}
export interface CaptureScene {
    image: string;
    views: CaptureView[];
}
export interface Refusal {
    detail: string | RefusalProblem[];
}
export interface RefusalProblem {
    msg: string;
}
export interface Health {
    server: string;
    protocol: number;
    port: number;
    proof: string | null;
    token_proof: string | null;
}
export interface Stopped {
    stopped: boolean;
    shut_down: boolean;
    kind: DeviceKind | null;
}
export interface DeviceList {
    devices: DeviceChoice[];
}
export interface RecordingFile {
    name: string;
    path: string;
    format: 'mp4' | 'gif' | 'png';
    bytes: number;
    width: number;
    height: number;
}
export interface Recording {
    id: string;
    kind: 'film' | 'picture';
    device: string;
    started_at: string;
    duration_ms: number;
    title: string | null;
    by: string | null;
    small: string | null;
    files: RecordingFile[];
    notes: string[];
    capture: RecordingCapture | null;
}
export interface RecordingCapture {
    fps: number;
    pictures: number;
    busiest_fps: number;
    longest_gap_ms: number;
    stutters: boolean;
}
export interface RecordingList {
    recordings: Recording[];
    recording: RecordingState | null;
    finishing: RecordingFinishing[];
    offers: ('delete' | 'copy' | 'show')[];
}
export interface RecordingFinishing {
    id: string;
    device: string;
    started_at: string;
    recorded_ms: number;
    stopped_by_itself: boolean;
    paths: string[];
}
export interface RecordingStopped {
    recording: Recording;
    recorded_ms: number;
    stopped_by_itself: boolean;
    rendering: boolean;
}
export interface TouchSetup {
    state: TouchSetupState;
    message: string;
    team: string | null;
    team_from: TeamSource | null;
    last_error: string | null;
}
export interface Chosen {
    udid: string;
}
export interface EmbedTicket {
    url: string;
    expires_in_s: number;
}
export interface Exchanged {
    token: string;
    scope: string;
    kind: SessionKind;
    expires_in_s: number;
}
export interface Lease {
    scope: string;
    expires_in_s: number;
    agent_idle_s: number;
}
export interface Pause {
    scope: string;
    paused: boolean;
    expires_in_s: number;
}
export interface TokenRecord {
    id: string;
    kind: TokenKind;
    scopes: string[];
    label: string;
    roots: string[];
    created: number;
    host: string;
}
export interface MadeToken extends TokenRecord {
    token: string;
}
export interface TokenList {
    tokens: TokenRecord[];
}
export interface Revoked {
    revoked: boolean;
}
export interface PlaceAnswer {
    said: string;
    passed: boolean;
    device: Record<string, unknown> | null;
    pictures_shown: ImageContent[];
}
export interface InstalledApp {
    bundle_id: string;
    name: string;
    version: string;
    running: boolean | null;
    in_front: boolean | null;
}
export interface AppsAnswer extends PlaceAnswer {
    apps: InstalledApp[];
}
export interface AppAnswer extends PlaceAnswer {
    bundle_id: string;
    installed: boolean;
    permissions: Record<string, unknown> | null;
}
export interface LogAnswer extends PlaceAnswer {
    lines: string[];
    more: boolean;
}
export interface Crash {
    at: number;
    app: string;
    ended: string;
    report: string;
}
export interface CrashesAnswer extends PlaceAnswer {
    crashes: Crash[];
    more: boolean;
}
export interface StateAnswer extends PlaceAnswer {
    state: Record<string, unknown>;
    baseline: Record<string, unknown> | null;
    drift: string[] | null;
}
export interface ElementsAnswerScreen {
    elements: Record<string, unknown>[];
}
export interface ElementsAnswer extends PlaceAnswer {
    screen: ElementsAnswerScreen;
}
export interface PictureAnswerPictures {
    width_px: number;
    height_px: number;
    saved: string | null;
}
export interface PictureAnswer extends PlaceAnswer {
    pictures: PictureAnswerPictures[];
}
export interface AgentTool {
    name: string;
    description: string;
    inputSchema: Record<string, unknown>;
}
export interface AgentManifest {
    tools: AgentTool[];
    instructions: string;
}
export interface TextContent {
    type: 'text';
    text: string;
}
export interface ImageContent {
    type: 'image';
    data: string;
    mimeType: string;
}
export interface ToolResult {
    content: (TextContent | ImageContent)[];
    isError: boolean;
}
export interface InputRefused {
    type: 'input_refused';
    reason: string;
    code: ReasonCode | null;
}
export interface TextBox {
    text: string;
    confidence: number;
    x: Share;
    y: Share;
    w: Share;
    h: Share;
}
export interface ScreenText {
    type: 'screen_text';
    id: string;
    hold_ms: number;
    boxes: TextBox[];
}
export interface FlagRule {
    kind: 'flag';
}
export interface WholeRule {
    kind: 'whole';
    low: number;
    high: number;
}
export interface ChoiceRule {
    kind: 'choice';
    options: string[];
}
export interface TextRule {
    kind: 'text';
    format: string;
    max_length: number;
    required: boolean;
    example: string;
    suggestions: string[] | null;
}
export interface OriginsRule {
    kind: 'origins';
    max_items: number;
}
export type RuleSpec = FlagRule | WholeRule | ChoiceRule | TextRule | OriginsRule;
export type SettingValue = boolean | number | string | string[];
export interface SettingOrigin {
    layer: SettingLayer;
    detail: string | null;
}
export interface SettingsSection {
    id: string;
    title: string;
    doc: string;
    said: string;
    under: string | null;
}
export interface ValueName {
    value: string;
    said: string;
}
export interface SettingEntry {
    path: string;
    section: string;
    doc: string;
    rule: RuleSpec;
    value: SettingValue;
    default: SettingValue;
    origin: SettingOrigin;
    effect: SettingEffect;
    reach: SettingReach;
    sensitive: boolean;
    locked: string | null;
    command: string;
    said: string;
    hint: string;
    unit: string;
    common: number | null;
    names: ValueName[];
}
export interface SettingsView {
    scope: string;
    access: SettingsAccess;
    notice: string | null;
    sections: SettingsSection[];
    settings: SettingEntry[];
}
export interface SettingValueChange {
    path: string;
    value: SettingValue;
}
export interface SettingsChange {
    target: SettingsTarget;
    set: SettingValueChange[];
    unset: string[];
    confirmation: string | null;
}
export interface SettingsProblem {
    path: string;
    message: string;
}
export interface PendingConfirmation {
    id: string;
    summary: string;
    command: string;
    expires_in_s: number;
    tries_left: number | null;
}
export interface SettingsRefusal {
    detail: string;
    errors: SettingsProblem[];
    confirmation: PendingConfirmation | null;
}
export interface ReasonAbout {
    app: string | null;
    agent: string | null;
    other: string | null;
    device: string | null;
    udid: string | null;
    count: number | null;
}
export interface Notice {
    type: 'notice';
    reason: string;
    code: ReasonCode;
    about: ReasonAbout | null;
}
export interface ScopeStatusStream {
    encoding: EncodingSetting;
    fps: number;
}
export interface ScopeStatusCursor {
    enabled: boolean;
    lead_ms: number;
}
export interface ScopeStatusViewer {
    appearance: ViewerAppearance;
}
export interface ScopeStatus {
    enabled: boolean;
    reason: string | null;
    code: ReasonCode | null;
    about: ReasonAbout | null;
    device: Device | null;
    stream: ScopeStatusStream;
    cursor: ScopeStatusCursor;
    viewer: ScopeStatusViewer;
    connector: string | null;
    capabilities: Capability[];
    fallback_reason: string | null;
    fallback_code: ReasonCode | null;
    default_udid: string | null;
}
export interface Started extends ScopeStatus {
    ticket: string;
}
export interface DeviceChoice {
    udid: string;
    name: string;
    runtime: string;
    state: string;
    created: boolean;
    kind: DeviceKind;
    connection: Connection | null;
    detail: string | null;
    usable: boolean;
    agents: Agent[];
}
export interface StatusEvent extends Device {
    type: 'status';
    code: ReasonCode | null;
    about: ReasonAbout | null;
}
export interface StreamStart {
    type: 'stream';
    encoding: Encoding;
}
