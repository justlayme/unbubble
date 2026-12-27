// Wire types shared with the Unbubble helper (unbubble/rpc.py).

export const PROTOCOL_VERSION = 1;
export const PORTS = [47613, 47614, 47615, 47616] as const;

export type Platform = "mac" | "windows" | "linux";

export interface Hello {
  app: string;
  version: string;
  protocol: number;
  /** "export-options": the search, selection, previews and options of 1.3. Helpers before it have no list. */
  features?: string[];
  platform: Platform;
  os_version: string;
  transport: "direct" | "relay";
  /** Apple's iPhone driver (always ready outside Windows). */
  drivers: DriverStatus;
  export_dir: string;
  job: { kind: "capture" | "export" | "recording"; last: ServerEvent | null; /** Asked to stop, and clearing up. */ stopping?: boolean } | null;
  /** How the last export ended, until `export.acknowledge` says that somebody has seen it. */
  last_export?: LastExport | null;
  /** The same of every export that nobody has seen the end of, oldest first. Helpers before "ended-exports" have `last_export` only. */
  ended_exports?: LastExport[];
}

export type LastExport = { id: string } & Extract<ServerEvent, { event: "export.saved" | "export.failed" | "export.cancelled" }>;

export interface DriverStatus {
  installed: boolean;
  running: boolean;
  winget: boolean;
}

export interface Device {
  udid: string;
  connection: "USB";
  name: string | null;
  model: string | null;
  ios: string | null;
  paired: boolean;
  state: "ready" | "needs_trust" | "locked" | "connected";
  synced: boolean;
  last_sync: number | null;
}

export interface ArchiveInfo {
  id: string;
  source: "iphone" | "mac" | "import" | "screen_recording";
  label: string;
  device_name?: string;
  model?: string;
  ios?: string;
  udid?: string;
  created: number;
  threads?: number;
  messages?: number;
  attachments?: number;
  missing_attachments?: number;
  first_ts?: number | null;
  last_ts?: number | null;
  format_version?: number;
  incremental?: boolean;
  new_files?: number;
  /** Screen recordings: the video it was read from, and when it was recorded (local time). */
  video?: string;
  recorded_at?: string | null;
}

export interface Person {
  id: number;
  name: string;
  addresses: string[];
  is_contact: boolean;
}

export interface Thread {
  id: number;
  title: string;
  is_group: boolean;
  services: string[];
  participants: Person[];
  message_count: number;
  attachment_count: number;
  from_me_count: number;
  first_ts: number | null;
  last_ts: number | null;
  last_preview: string | null;
}

export interface Attachment {
  id: number;
  name: string | null;
  mime: string | null;
  uti: string | null;
  bytes: number | null;
  missing: boolean;
  /** Why it is missing: Messages has no file for it, or the file wasn't in the data that was read. */
  missing_reason: "no_path" | "not_received" | null;
  is_sticker: boolean;
}

/** One part of a message that has several, or that was edited or unsent. */
export interface MessagePart {
  part: number;
  state: "kept" | "edited" | "unsent";
  text: string | null;
  attachment_guid?: string;
  unsend_failed?: boolean;
}

export interface Reaction {
  kind: string;
  emoji: string | null;
  part: number;
  from_me: boolean;
  sender: string;
  /** The name, with an address when two people in the conversation share it. */
  sender_label?: string;
  handle: string | null;
  ts: number | null;
}

export interface Message {
  id: number;
  guid: string;
  ts: number | null;
  from_me: boolean;
  sender: string;
  /** The name to show: with an address when two people in the conversation share it. */
  sender_label?: string;
  sender_id: number | null;
  // Archives made before format 2 didn't record these: null there means unknown.
  /** The address it came from; null when you sent it. */
  handle: string | null;
  handle_service: string | null;
  /** Your account and your number or address it was sent from or received on. */
  account?: string | null;
  line?: string | null;
  text: string | null;
  /** Exactly as stored, spaces and placeholders included. */
  raw_text: string | null;
  subject: string | null;
  service: string | null;
  kind: "message" | "system" | "unsent";
  system_text: string | null;
  /** What the line is about, e.g. "member_left"; "unknown" when Messages used a code we don't know. */
  event: string | null;
  related_guid: string | null;
  effect: string | null;
  app: string | null;
  /** Null with a `reply_to_guid` means the message replied to isn't in the archive; that several
   *  messages have this GUID, so which one was answered isn't known (`reply_to_unclear`); or, in a
   *  filtered export, that the filter left it out (`reply_to_left_out`). */
  reply_to: {
    guid: string;
    text: string;
    sender: string;
    sender_label?: string;
    /** Set when the words that were answered can't be shown; `text` then says so. */
    part_state?: "unsent" | "message_unsent" | "unavailable" | null;
  } | null;
  reply_to_guid: string | null;
  reply_to_left_out?: boolean;
  reply_to_unclear?: boolean;
  reply_to_part: number | null;
  /** Every wording, grouped by part; text is null when a version couldn't be decoded. */
  edits: { text: string | null; ts: number | null; part?: number; damaged?: boolean; raw_text?: string }[] | null;
  /** True for every edited message, also when `edits` is null because no earlier wording is stored. */
  edited?: boolean;
  edited_ts?: number | null;
  /** The address you sent it to, in a conversation with one person. */
  sent_to?: string | null;
  /** Set when a message of yours may not have gone out; `notes` explains the first three. */
  send_state?: "failed" | "failed_but_delivered" | "scheduled" | "unconfirmed" | null;
  is_unsent: boolean;
  unsend: { state: "all" | "part" | "failed"; ts: number | null; parts: number[] | null; failed_parts: number[] | null } | null;
  parts: MessagePart[] | null;
  notice: "undecodable" | "damaged_text" | "empty" | "spaces" | null;
  /** Plain sentences explaining anything unusual, ready to show. */
  notes: string[];
  /** Screen recordings: set when somebody changed the words, with what was read at first. */
  corrected?: { read_as: string | null };
  /** Screen recordings: the words above this part of the conversation that its time comes from. */
  time_heading?: string;
  chat_guids?: string[] | null;
  also_in_threads?: number[] | null;
  is_audio: boolean;
  read_ts: number | null;
  delivered_ts: number | null;
  attachments: Attachment[];
  reactions: Reaction[];
}

export interface MessagePage {
  messages: Message[];
  next_before: [number, number] | null;
  anchor?: number;
  has_newer?: boolean;
}

export interface SearchHit {
  id: number;
  thread_id: number;
  thread_title: string;
  ts: number | null;
  sender: string;
  snippet: string; // \u0002 … \u0003 mark the matched terms
}

/** Which messages. Leaving a field out means everything; an empty list is an error. */
export interface Selection {
  threads?: number[] | null;
  /** "2024-03-01", "2024-03-01T09:30" or with seconds, in the chosen time zone. Both ends are included. */
  start?: string | null;
  end?: string | null;
  /** Ids of people, and "me". */
  people?: (number | "me")[] | null;
  attachments?: ("any" | AttachmentType)[] | null;
  /** Your own numbers and addresses, from `archive.facets`. */
  lines?: string[] | null;
  services?: string[] | null;
  messages?: number[] | null;
  /** Words, "phrases", AND OR NOT, NEAR/5, beginnings* and ^starts. */
  search?: string | null;
  search_in?: ("text" | "subject" | "event" | "earlier" | "files")[];
}

export type AttachmentType = "photo" | "video" | "audio" | "document" | "contact" | "location" | "sticker" | "other";

/** A result of `archive.find`. */
export interface FoundMessage extends SearchHit {
  from_me: boolean;
  sender_id: number | null;
  kind: Message["kind"];
  found_in: NonNullable<Selection["search_in"]>;
  attachments: number;
}

export interface FindPage {
  total: number;
  hits: FoundMessage[];
  /** Pass as `after` for the next page. */
  next: [number, number] | null;
  understood_as: string | null;
  /** Pass both to `export.start` to save exactly these results. */
  selection: Selection;
  time_zone: string;
}

/** `total` is the sum of the other counts of messages. */
export interface MessageCounts {
  total: number;
  attachments: number;
  you: number;
  unknown_sender: number;
  updates: number;
  not_sent: number;
  people: (Person & { messages: number; attachments: number; first_ts: number | null; last_ts: number | null })[];
}

export interface PhoneNumber {
  /** Null when the archive doesn't say which of `possible_addresses` was used. */
  address: string | null;
  stored_as: string[];
  person_id: number | null;
  name: string;
  is_contact: boolean;
  possible_addresses: string[] | null;
  received: number;
  sent: number;
  first_ts: number | null;
  last_ts: number | null;
  services: string[];
}

export interface Facet {
  value: string;
  messages: number;
}

/** Fields that are left out get the defaults of `export.formats`; unknown ones are an error. */
export interface ExportOptions {
  formats?: ExportFormat[];
  selection?: Selection;
  include_attachments?: boolean;
  /** An IANA name; the computer's own when left out. */
  time_zone?: string;
  clock?: 12 | 24;
  settings?: Partial<Record<ExportFormat, Record<string, unknown>>>;
}

/** Describes one thing that can be chosen, enough to draw a control for it. */
export interface OptionInfo {
  name: string;
  type: string;
  list: boolean;
  optional: boolean;
  default: unknown;
  choices: (string | number)[] | null;
  min: number | null;
  max: number | null;
  secret: boolean;
  help: string;
}

export interface FormatInfo {
  name: ExportFormat;
  label: string;
  detail: string;
  /** False while a format isn't finished: it can't be chosen. */
  available: boolean;
  /** True when it only works together with another format. */
  needs_others: boolean;
  settings: OptionInfo[];
  /** Several settings at once, by name: what each changes. Chosen as the setting "preset", which only
   *  fills in what isn't sent, so send the settings the person changed and not all of them. */
  presets: Record<string, Record<string, unknown>>;
}

/** What somebody wants an export for: options to start from. */
export interface Purpose {
  name: string;
  label: string;
  detail: string;
  options: Pick<ExportOptions, "formats" | "include_attachments" | "clock" | "settings">;
}

export interface OptionsCatalog {
  formats: FormatInfo[];
  purposes: Purpose[];
  selection: OptionInfo[];
  defaults: Required<ExportOptions>;
}

/** The first pages of a PDF, made by the code that writes it. */
export interface PdfPreview {
  /** base64 */
  pdf: string;
  pages: number;
  /** Null when all conversations go into one PDF. */
  conversation: string | null;
  /** True when the PDF goes on after these pages. Totals that are only known at its end then show as "…". */
  more: boolean;
}

export interface ExportSaved {
  path: string;
  formats?: ExportFormat[];
  problems?: ExportProblem[];
  problem_count?: number;
  /** Written, but not as the phone shows it, e.g. with writing that couldn't be drawn. */
  limits?: ExportProblem[];
  limit_count?: number;
  conversations?: number;
  messages?: number;
  left_out?: number;
  /** Attachments that the phone or computer had no file for. */
  missing_attachments?: number;
  record?: EvidenceRecord | null;
  /** The formats that lack something, as "Plain text: 2 of 7 messages, 1 of 2 conversations". */
  incomplete?: string[];
  archive_id?: string;
  /** For `export.acknowledge`. */
  export_id?: string;
}

export interface ExportPlan {
  conversations: number;
  messages: number;
  left_out: number;
  undated_left_out: number;
  /** Messages that were left out because the archive doesn't say what a filter asks about, in sentences. */
  unjudged_lines?: string[];
  attachments: { on_device: number; missing: number; bytes: number; included: boolean };
  /** The filter in sentences, as the export will show it. */
  filter: string[];
  time_zone: string;
  formats: ExportFormat[];
  threads: (Pick<Thread, "id" | "title" | "is_group" | "message_count" | "attachment_count" | "first_ts" | "last_ts"> & { left_out: number })[];
}

export interface Summary extends ArchiveInfo {
  stats: Record<string, unknown>;
  busiest: { id: number; title: string; message_count: number }[];
  per_year: { year: string; count: number }[];
}

export type ExportFormat = "html" | "pdf" | "json" | "csv" | "xlsx" | "txt" | "rsmf" | "attachments" | "evidence";

/** Something an export couldn't write; everything else in it is complete. */
export interface ExportProblem {
  kind: "conversation" | "attachment" | "signature" | "package" | "leftover";
  what: string;
  reason: string;
  format: ExportFormat | null;
}

/** The evidence record of an export. Show `sha256` so that it can be noted somewhere else: it stands
 *  for all the other hashes. */
export interface EvidenceRecord {
  files: number;
  /** Of SHA256SUMS.txt. */
  sha256: string;
  /** Where the ZIP is, or null when there is none; `package_error` then says why, if it was wanted. */
  package: string | null;
  package_sha256: string | null;
  package_error?: string;
}

/** Lists hold at most 200 entries; `counts` has the whole number of each. */
export interface Verification {
  ok: boolean;
  /** The result in one sentence, which never says more than was checked. */
  headline: string;
  /** What the hash that was given says, or what can't be known without one. */
  about_hash: string;
  /** Every listed file is here and the same, and no other is. */
  files_match: boolean;
  /** What the given hash belongs to: the list, the ZIP, or neither. */
  fits: "list" | "package" | "neither" | null;
  path: string;
  listed: number;
  matching: number;
  changed: { path: string; reason: string }[];
  missing: string[];
  added: string[];
  renamed: { from: string; to: string }[];
  /** What is wrong with the list of hashes itself. */
  record_problems: string[];
  /** Files such as .DS_Store that computers add by themselves. They don't make `ok` false. */
  system_files: string[];
  record_sha256: string;
  package_sha256: string | null;
  expected: string | null;
  as_expected: boolean | null;
  counts: Record<"changed" | "missing" | "added" | "renamed" | "record_problems" | "system_files", number>;
}

export type ServerEvent =
  | { event: "capture.phase"; data: { phase: CapturePhase; message: string; incremental?: boolean } }
  | { event: "capture.progress"; data: { phase: CapturePhase; fraction: number; message?: string } }
  | { event: "capture.done"; data: { archive_id: string; summary: Summary } }
  | { event: "capture.failed"; data: HelperErrorData }
  | { event: "capture.cancelled"; data: Record<string, never> }
  | { event: "export.progress"; data: { fraction: number; message: string } }
  | { event: "export.saved"; data: ExportSaved }
  | { event: "verify.progress"; data: { fraction: number; message: string } }
  | { event: "export.done"; data: { archive_id: string } }
  | { event: "export.failed"; data: HelperErrorData & { export_id?: string } }
  | { event: "export.cancelled"; data: { export_id?: string } }
  | { event: "recording.progress"; data: { fraction: number; message: string } }
  | { event: "recording.event"; data: RecordingEvent }
  | { event: "recording.done"; data: { archive_id: string; summary: Summary } }
  | { event: "recording.failed"; data: HelperErrorData }
  | { event: "recording.cancelled"; data: Record<string, never> }
  | { event: "drivers.progress"; data: { phase: "installing" | "starting"; message: string } };

export type CapturePhase = "trust" | "stream" | "unpack" | "rebuild";

export interface HelperErrorData {
  code: string;
  message: string;
  hint?: string;
  [key: string]: unknown;
}

export class HelperError extends Error {
  readonly code: string;
  readonly data: HelperErrorData;
  constructor(data: HelperErrorData) {
    super(data.message);
    this.code = data.code;
    this.data = data;
  }
}

/** A video in the connected iPhone's camera roll. */
export interface DeviceVideo {
  path: string;
  name: string;
  bytes: number;
  modified: number;
  likely_screen_recording: boolean;
}

/** Live while a recording is read: messages as they're found, and time left. */
export type RecordingEvent =
  | { type: "messages"; messages: { text: string; from_me: boolean }[]; found: number }
  | { type: "eta"; seconds: number };

/** A message worth a glance, with how it looked in the video (base64 JPEG). */
export interface ReviewItem {
  index: number;
  text: string;
  from_me: boolean;
  sender: string;
  image: string | null;
  before: string | null;
  after: string | null;
}

/** What was read from a screen recording, for the confirm step. */
export interface RecordingInfo {
  title: string;
  is_group: boolean;
  recorded_at: string | null;
  video: string;
  names: Record<string, string>;
  people: { name: string; messages: number }[];
  messages: number;
  /** Messages worth a glance: emoji, unreadable bubbles, low-confidence readings. */
  unsure: number;
  /** The last few messages, for a glance at the result. */
  preview: { text: string; from_me: boolean }[];
  warnings: string[];
}

/** Everything the helper can be asked, with parameter and result types. */
export interface Methods {
  hello: [{ client?: string }, Hello];
  "devices.list": [Record<string, never>, Device[]];
  "devices.known": [Record<string, never>, { udid: string; device_name?: string; last_sync?: number; synced: boolean }[]];
  "devices.forget": [{ udid: string }, { forgotten: boolean }];
  "capture.start": [{ udid: string; password?: string }, { started: boolean }];
  "job.cancel": [Record<string, never>, { cancelled: boolean }];
  "drivers.status": [Record<string, never>, DriverStatus];
  "drivers.install": [Record<string, never>, { ok: boolean; reason?: "declined" | "failed" | "not_running"; fallback?: "store"; detail?: string }];
  "archives.list": [Record<string, never>, ArchiveInfo[]];
  "archive.summary": [{ archive_id: string }, Summary];
  "archive.threads": [
    {
      archive_id: string;
      query?: string;
      sort?: "recent" | "oldest" | "name" | "messages";
      kind?: "group" | "one_to_one" | null;
      service?: string | null;
      person?: number | null;
      with_attachments?: boolean;
    },
    Thread[],
  ];
  "archive.counts": [{ archive_id: string; thread_id?: number }, MessageCounts];
  "archive.numbers": [{ archive_id: string }, PhoneNumber[]];
  "archive.facets": [{ archive_id: string }, { services: Facet[]; /** Null in archives that didn't record them. */ lines: Facet[] | null; attachments: Facet[] }];
  "archive.find": [
    {
      archive_id: string;
      selection?: Selection;
      time_zone?: string;
      sort?: "newest" | "oldest";
      limit?: number;
      after?: [number, number] | null;
      /** The last word may be unfinished. */
      typing?: boolean;
    },
    FindPage,
  ];
  "archive.messages": [{ archive_id: string; thread_id: number; before?: [number, number] | null; limit?: number }, MessagePage];
  "archive.locate": [{ archive_id: string; thread_id: number; message_id: number }, MessagePage];
  "archive.search": [{ archive_id: string; query: string; thread_id?: number }, SearchHit[]];
  "archive.delete": [{ archive_id: string }, { deleted: boolean }];
  "archive.thread_dump": [{ archive_id: string; thread_id: number }, { thread: Thread; messages: Message[] }];
  "attachment.get": [{ archive_id: string; attachment_id: number; size?: "thumb" | "preview" }, { mime: string; name: string; data: string }];
  "export.start": [
    // Helpers before 1.3 don't know `options`: there, send the second form. In it, leave thread_ids
    // out for every conversation; an empty list is an error.
    | { archive_id: string; options: ExportOptions; destination?: string }
    | { archive_id: string; formats: ExportFormat[]; thread_ids?: number[]; include_attachments?: boolean; destination?: string },
    { started: boolean; destination: string },
  ];
  "export.preview": [{ archive_id: string; options?: ExportOptions }, ExportPlan];
  "export.preview_pages": [{ archive_id: string; options?: ExportOptions; pages?: number; thread_id?: number }, PdfPreview];
  "export.formats": [Record<string, never>, OptionsCatalog];
  /** Checks an export folder or its ZIP. `expect` is the hash that was noted when it was made. */
  "export.verify": [{ path: string; expect?: string }, Verification];
  /** Helpers with the feature "verify-cancel". */
  "export.verify_cancel": [Record<string, never>, { ok: boolean }];
  /** Helpers with the feature "last-export": somebody has seen how this export ended. */
  "export.acknowledge": [{ export_id: string }, { ok: boolean }];
  "export.choose_file": [{ kind: "certificate" | "zip" }, { path: string | null }];
  "export.reveal": [{ path: string }, { ok: boolean }];
  "export.choose_folder": [{ initial?: string }, { path: string | null; cloud_synced?: boolean }];
  "recording.choose": [Record<string, never>, { path: string | null; name?: string; bytes?: number }];
  "recording.device_videos": [{ udid: string }, DeviceVideo[]];
  "recording.start": [{ path?: string; udid?: string; device_path?: string; recorded_at?: string; upload_id?: string }, { started: boolean }];
  "recording.upload_ticket": [{ name: string; bytes: number }, { upload_id: string; url: string }];
  "recording.review": [{ archive_id: string }, ReviewItem[]];
  "recording.info": [{ archive_id: string }, RecordingInfo];
  "recording.update": [
    { archive_id: string; recorded_at?: string; names?: Record<string, string>; title?: string; edits?: Record<string, string | null> },
    { summary: Summary },
  ];
  "export.check_folder": [{ path: string }, { path: string; cloud_synced: boolean; exists: boolean; free?: number | null }];
}
export type Method = keyof Methods;
export type Params<M extends Method> = Methods[M][0];
export type Result<M extends Method> = Methods[M][1];
