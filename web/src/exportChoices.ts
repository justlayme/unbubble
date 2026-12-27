// What somebody chose for an export, and how it becomes the helper's options.
//
// Only what differs from the purpose is kept and sent. The helper fills in the rest, so a purpose or a
// default that improves in a later version reaches everybody who never changed it.

import type {
  AttachmentType, ExportFormat, ExportOptions, FormatInfo, OptionInfo, OptionsCatalog, Purpose, Selection,
} from "./connect/protocol";
import { HOST } from "./config";
import { NOT_REMEMBERED, SETTING_COPY } from "./exportCopy";

type Values = Record<string, unknown>;
type Settings = Partial<Record<ExportFormat, Values>>;

export interface Choices {
  purpose: string;
  formats: ExportFormat[];
  include_attachments: boolean;
  clock: 12 | 24;
  /** Null: this computer's. */
  time_zone: string | null;
  settings: Settings;
}

// ---- which messages -------------------------------------------------------------------------------

export interface Filter {
  /** A day, or a day and time ("2024-03-01T09:30"); empty for no limit. */
  start: string;
  end: string;
  people: (number | "me")[];
  attachments: ("any" | AttachmentType)[];
  services: string[];
  lines: string[];
  search: string;
  /** Empty for everywhere. */
  search_in: NonNullable<Selection["search_in"]>;
}

export const NO_FILTER: Filter = { start: "", end: "", people: [], attachments: [], services: [], lines: [], search: "", search_in: [] };

/** How many kinds of limits are set. The two dates count as one. */
export function limits(f: Filter): number {
  return [f.start || f.end, f.people.length, f.attachments.length, f.services.length, f.lines.length, f.search.trim()].filter(Boolean).length;
}

/** The parts that are set. An empty list would be an error for the helper, and rightly so. */
export function toSelection(f: Filter, scope: Pick<Selection, "threads" | "messages"> = {}): Selection {
  return {
    ...scope,
    ...(f.start && { start: f.start }),
    ...(f.end && { end: f.end }),
    ...(f.people.length && { people: f.people }),
    ...(f.attachments.length && { attachments: f.attachments }),
    ...(f.services.length && { services: f.services }),
    ...(f.lines.length && { lines: f.lines }),
    ...(f.search.trim() && { search: f.search.trim(), ...(f.search_in.length && { search_in: f.search_in }) }),
  };
}

// ---- settings -------------------------------------------------------------------------------------

export const formatInfo = (catalog: OptionsCatalog, name: ExportFormat): FormatInfo | undefined => catalog.formats.find((f) => f.name === name);
export const purposeOf = (catalog: OptionsCatalog, name: string): Purpose => catalog.purposes.find((p) => p.name === name) ?? catalog.purposes[0]!;

export function fromPurpose(purpose: Purpose): Choices {
  return {
    purpose: purpose.name,
    formats: purpose.options.formats ?? [],
    include_attachments: purpose.options.include_attachments ?? true,
    clock: purpose.options.clock ?? 12,
    time_zone: null,
    settings: {},
  };
}

/** What a setting is when the person doesn't touch it: the purpose's value, else the preset's, else the default. */
function usual(catalog: OptionsCatalog, c: Choices, format: ExportFormat, name: string): unknown {
  const given = purposeOf(catalog, c.purpose).options.settings?.[format] ?? {};
  if (name in given) return given[name];
  const info = formatInfo(catalog, format);
  if (name !== "preset") {
    const preset = info?.presets[String(settingValue(catalog, c, format, "preset"))] ?? {};
    if (name in preset) return preset[name];
  }
  return info?.settings.find((s) => s.name === name)?.default;
}

export function settingValue(catalog: OptionsCatalog, c: Choices, format: ExportFormat, name: string): unknown {
  const own = c.settings[format] ?? {};
  return name in own ? own[name] : usual(catalog, c, format, name);
}

export function withSetting(catalog: OptionsCatalog, c: Choices, format: ExportFormat, name: string, value: unknown): Choices {
  const own = { ...c.settings[format] };
  delete own[name];
  const without = { ...c, settings: { ...c.settings, [format]: own } };
  if (value === undefined || JSON.stringify(value) === JSON.stringify(usual(catalog, without, format, name))) return without;
  return { ...c, settings: { ...c.settings, [format]: { ...own, [name]: value } } };
}

/** Whether a setting means anything next to the others, e.g. a Bates prefix only with Bates numbers. */
export function applies(catalog: OptionsCatalog, c: Choices, format: ExportFormat, name: string): boolean {
  const when = SETTING_COPY[`${format}.${name}`]?.when;
  if (!when) return true;
  const other = settingValue(catalog, c, format, when.name);
  return "is" in when ? other === when.is : Boolean(other);
}

/** The settings of a case or a person that were typed in: what an export says about itself, not how it looks. */
function caseDetails(settings: Settings, own: boolean): Settings {
  const out: Settings = {};
  for (const [f, values] of Object.entries(settings) as [ExportFormat, Values][]) {
    const kept = Object.entries(values ?? {}).filter(([key]) => NOT_REMEMBERED.has(`${f}.${key}`) === own);
    if (kept.length) out[f] = Object.fromEntries(kept);
  }
  return out;
}

function merged(...all: Settings[]): Settings {
  const out: Settings = {};
  for (const s of all) for (const [f, values] of Object.entries(s) as [ExportFormat, Values][]) out[f] = { ...out[f], ...values };
  return out;
}

/** What a search in the library limits an export to. `typed` is what is in the search box and `answer` what the
 *  helper said to exactly that, if it has. The box finds conversations by name too: words that no message has, but the
 *  name of a conversation does (`names`), aren't there to choose messages by. Everything else stays, also when it finds
 *  nothing: without it, the export would hold every message. */
export function searchToSave(typed: string, answer: { total: number; search?: string | null } | null, names: boolean): string {
  if (!typed) return "";
  if (!answer) return typed;
  return answer.total === 0 && names ? "" : (answer.search ?? typed);
}

/** The usual start of an export of what was found in the library. A day there is a day of this computer's time zone, so
 *  another one that is remembered would save other messages than were found. */
export function recallFor(catalog: OptionsCatalog, filter: Pick<Filter, "start" | "end">, name?: string): Choices {
  const c = recall(catalog, name);
  return filter.start || filter.end ? { ...c, time_zone: null } : c;
}

/** Whether these choices ask for the details of a case: a purpose that is about one, or any other with an evidence record. */
export const asksForCase = (c: Pick<Choices, "purpose" | "formats">) => c.purpose === "court" || c.purpose === "ediscovery" || c.formats.includes("evidence");

/** `settings` without those that `others` has. */
function without(settings: Settings, others: Settings): Settings {
  const out: Settings = {};
  for (const [f, values] of Object.entries(settings) as [ExportFormat, Values][]) {
    out[f] = Object.fromEntries(Object.entries(values).filter(([name]) => !(name in (others[f] ?? {}))));
  }
  return out;
}

/** What was chosen and typed for each purpose while the dialog is open, so that looking at another one loses
 *  nothing. It lives in memory only: see `remember` for what is kept. */
export class PurposeMemory {
  private readonly chosen = new Map<string, Choices>();
  private typed: Settings = {};
  /** Those that came along to the purpose shown now: one of them that isn't there any more was cleared. */
  private brought: Settings = {};

  /** `found`: what the dialog was opened with, see `recallFor`. */
  constructor(private readonly found: Pick<Filter, "start" | "end"> = NO_FILTER) {}

  /** Go from one purpose to another. The details of a case come along to every purpose that asks for them. */
  switch(catalog: OptionsCatalog, from: Choices, to: string): Choices {
    this.chosen.set(from.purpose, from);
    if (asksForCase(from)) this.typed = merged(without(this.typed, this.brought), caseDetails(from.settings, true));
    const next = this.chosen.get(to) ?? recallFor(catalog, this.found, to);
    this.brought = asksForCase(next) ? this.typed : {};
    return asksForCase(next) ? { ...next, settings: merged(caseDetails(next.settings, false), this.typed) } : next;
  }
}

/** The usual choices of the purpose again. What was typed about the case isn't a choice, and stays. */
export function usualAgain(catalog: OptionsCatalog, c: Choices): Choices {
  return { ...fromPurpose(purposeOf(catalog, c.purpose)), settings: caseDetails(c.settings, true) };
}

export function isUsual(catalog: OptionsCatalog, c: Choices): boolean {
  const p = fromPurpose(purposeOf(catalog, c.purpose));
  return (
    [...c.formats].sort().join() === [...p.formats].sort().join() && c.include_attachments === p.include_attachments && c.clock === p.clock &&
    c.time_zone === null && Object.values(caseDetails(c.settings, false)).every((s) => Object.keys(s ?? {}).length === 0)
  );
}

export function toOptions(catalog: OptionsCatalog, c: Choices, selection: Selection): ExportOptions {
  const purpose = purposeOf(catalog, c.purpose).options.settings ?? {};
  const settings: Settings = {};
  for (const f of c.formats) {
    // What the person can't see any more isn't sent: it could contradict what they do see.
    const values = Object.entries({ ...purpose[f], ...c.settings[f] }).filter(([name]) => applies(catalog, c, f, name));
    if (values.length) settings[f] = Object.fromEntries(values);
  }
  return {
    formats: c.formats, include_attachments: c.include_attachments, clock: c.clock, selection, settings,
    ...(c.time_zone && { time_zone: c.time_zone }),
  };
}

// ---- remembered for next time ---------------------------------------------------------------------

const KEY = "unbubble.export.1";

interface Remembered {
  purpose?: string;
  choices?: Record<string, Partial<Choices>>;
  /** Only in the app itself: a website has no business with the name of a folder. */
  folder?: string;
}

function read(): Remembered {
  try {
    const found: unknown = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    return found && typeof found === "object" ? (found as Remembered) : {};
  } catch {
    return {}; // private window, or somebody else's text
  }
}

function fits(info: OptionInfo, value: unknown): boolean {
  if (info.secret) return false;
  if (value === null) return info.optional;
  const items = info.list ? (Array.isArray(value) && value.length ? value : null) : [value];
  return Boolean(items?.every((v) => {
    if (info.choices) return info.choices.includes(v as string | number);
    if (info.type === "bool") return typeof v === "boolean";
    if (info.type === "str") return typeof v === "string";
    return typeof v === "number" && v >= (info.min ?? -Infinity) && v <= (info.max ?? Infinity);
  }));
}

/** The choices of last time for this purpose. What this version doesn't know any more is left out. */
export function recall(catalog: OptionsCatalog, name?: string): Choices {
  const saved = read();
  const purpose = purposeOf(catalog, name ?? saved.purpose ?? "keep");
  const usualOnes = fromPurpose(purpose);
  const last = saved.choices?.[purpose.name];
  if (!last || typeof last !== "object") return usualOnes;
  const formats = Array.isArray(last.formats) ? last.formats.filter((f) => formatInfo(catalog, f)?.available) : [];
  const settings: Settings = {};
  for (const f of catalog.formats) {
    const values = Object.entries(last.settings?.[f.name] ?? {}).filter(([key, value]) => {
      const info = f.settings.find((s) => s.name === key);
      return info && !NOT_REMEMBERED.has(`${f.name}.${key}`) && fits(info, value);
    });
    if (values.length) settings[f.name] = Object.fromEntries(values);
  }
  return {
    ...usualOnes,
    formats: formats.length ? formats : usualOnes.formats,
    include_attachments: typeof last.include_attachments === "boolean" ? last.include_attachments : usualOnes.include_attachments,
    clock: last.clock === 24 || last.clock === 12 ? last.clock : usualOnes.clock,
    time_zone: typeof last.time_zone === "string" ? last.time_zone : null,
    settings,
  };
}

/** Never the messages, dates or people chosen, nor what belongs to one case (NOT_REMEMBERED). With the dates of a search
 *  (`found`), the usual time zone was only put aside, so that stays remembered too. */
export function remember(c: Choices, folder?: string, found: Pick<Filter, "start" | "end"> = NO_FILTER): void {
  const settings = caseDetails(c.settings, false);
  const saved = read();
  const aside = found.start || found.end ? saved.choices?.[c.purpose]?.time_zone : null;
  try {
    localStorage.setItem(KEY, JSON.stringify({
      purpose: c.purpose,
      choices: { ...saved.choices, [c.purpose]: { ...c, settings, time_zone: c.time_zone ?? aside ?? null } },
      ...(HOST === "app" && (folder ?? saved.folder) && { folder: folder ?? saved.folder }),
    } satisfies Remembered));
  } catch {
    /* not remembered, and nothing depends on it */
  }
}

export const rememberedFolder = (): string | undefined => (HOST === "app" ? read().folder : undefined);
