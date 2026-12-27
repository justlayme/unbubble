import { useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { HelperError, type ExportFormat, type ExportPlan, type OptionsCatalog, type Selection, type Thread } from "../connect/protocol";
import { explain, type Explanation } from "../copy";
import {
  applies, asksForCase, formatInfo, isUsual, limits, NO_FILTER, purposeOf, PurposeMemory, recall, recallFor, remember, rememberedFolder, settingValue, toOptions,
  toSelection, usualAgain, withSetting, type Choices, type Filter,
} from "../exportChoices";
import { CASE_SETTINGS, nameOf, SETTING_GROUPS } from "../exportCopy";
import { bytes, count, span } from "../format";
import { getClient, useConnectStatus } from "../useHelper";
import type { ExportJob } from "../useExportJob";
import { ExportResult } from "./ExportResult";
import { DateFields, FilterFields, type Facets } from "./FilterFields";
import { Notice } from "./Notice";
import { PdfPreview } from "./PdfPreview";
import { SettingField } from "./SettingField";

export type Scope = "all" | "current" | "threads" | "messages";

/** What the dialog opens with: what was chosen or found in the library. */
export interface StartWith {
  scope: Scope;
  filter: Filter;
}

interface Props {
  open: boolean;
  startWith: StartWith;
  archiveId: string;
  catalog: OptionsCatalog;
  facets: Facets | null;
  current: Thread | null;
  threads: Thread[];
  pickedThreads: number[];
  pickedMessages: number[];
  job: ExportJob;
  onJob: (job: ExportJob) => void;
  onClose: () => void;
}

/** The choices of an export that was started, so that somebody whose export stopped or failed can go on from them. */
interface Draft {
  choices: Choices;
  scope: Scope;
  filter: Filter;
  folder: string;
}

interface Wrong {
  /** The option, e.g. "settings.pdf.margin" or "selection.start". */
  where: string;
  message: string;
  explanation: Explanation;
}

const WIDE = "(min-width: 921px)";
const ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

function useMedia(query: string): boolean {
  const [matches, setMatches] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const m = window.matchMedia(query);
    const update = () => setMatches(m.matches);
    m.addEventListener("change", update);
    return () => m.removeEventListener("change", update);
  }, [query]);
  return matches;
}

export function ExportDialog(props: Props) {
  const { open, job, onJob, onClose } = props;
  const ref = useRef<HTMLDialogElement>(null);
  const draft = useRef<Draft | null>(null);
  const status = useConnectStatus();
  const platform = status.state === "connected" ? status.hello.platform : "mac";
  const phase = job.name === "running" || job.name === "saved" ? job.name : "choose";

  useEffect(() => {
    const d = ref.current;
    if (open && d && !d.open) d.showModal();
    else if (!open && d?.open) d.close();
  }, [open]);

  // The content was replaced, so tell a screen reader where it is now.
  const before = useRef(phase);
  useEffect(() => {
    if (before.current !== phase && open) ref.current?.querySelector<HTMLElement>("[data-focus]")?.focus();
    before.current = phase;
  }, [phase, open]);

  const close = () => ref.current?.close();
  return (
    <dialog
      ref={ref}
      className={`sheet${phase === "choose" ? " export" : ""}`}
      aria-labelledby="export-title"
      onClose={() => {
        if (job.name === "saved" || job.name === "stopped" || job.name === "failed") onJob({ name: "idle" });
        onClose();
      }}
    >
      {open && phase === "choose" && <Choose {...props} draft={draft} close={close} />}
      {job.name === "running" && (
        <div className="sheet-body">
          <h2 id="export-title" tabIndex={-1} data-focus>
            {job.stopping ? "Stopping…" : "Saving…"}
          </h2>
          <div
            className="percent"
            style={{ fontSize: 72 }}
            role="progressbar"
            aria-label="Saving"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.floor(job.fraction * 100)}
            aria-valuetext={`${Math.floor(job.fraction * 100)}%, ${job.message}`}
          >
            {Math.floor(job.fraction * 100)}
            <small>%</small>
          </div>
          <div className="track" aria-hidden="true">
            <i style={{ transform: `scaleX(${job.fraction})` }} />
          </div>
          <p>{job.stopping ? "Removing what was written so far" : job.message}</p>
          <div className="sheet-actions">
            <button
              className="btn btn-quiet"
              disabled={job.stopping}
              onClick={() => {
                onJob({ ...job, stopping: true });
                void getClient().call("job.cancel", {}).catch(() => {});
              }}
            >
              Stop and remove
            </button>
            <button className="btn btn-primary" onClick={close}>
              Keep browsing
            </button>
          </div>
        </div>
      )}
      {job.name === "saved" && <ExportResult key={job.id} result={job.result} platform={platform} onAgain={() => onJob({ name: "idle" })} onDone={close} />}
    </dialog>
  );
}

function Choose({ startWith, archiveId, catalog, facets, current, threads, pickedThreads, pickedMessages, job, onJob, draft, close }: Props & { draft: RefObject<Draft | null>; close: () => void }) {
  const status = useConnectStatus();
  const wide = useMedia(WIDE);
  const [earlier] = useState(() => (job.name === "failed" || job.name === "stopped" ? draft.current : null));
  const [choices, setChoices] = useState<Choices>(() => earlier?.choices ?? recallFor(catalog, startWith.filter));
  const [purposes] = useState(() => new PurposeMemory(startWith.filter));
  const [scope, setScope] = useState<Scope>(earlier?.scope ?? startWith.scope);
  const [filter, setFilter] = useState<Filter>(earlier?.filter ?? startWith.filter);
  const [moreFilters, setMoreFilters] = useState(() => limits({ ...filter, start: "", end: "" }) > 0);
  const [previewAsked, setPreviewAsked] = useState(false);
  const [refused, setRefused] = useState<Explanation | null>(null);

  const selection = useMemo<Selection>(() => {
    if (scope === "messages") return { messages: pickedMessages }; // chosen one by one, so nothing else decides
    const only = scope === "current" && current ? { threads: [current.id] } : scope === "threads" ? { threads: pickedThreads } : {};
    return toSelection(filter, only);
  }, [scope, filter, current, pickedThreads, pickedMessages]);
  const options = useMemo(() => toOptions(catalog, choices, selection), [catalog, choices, selection]);
  const { plan, wrong, busy } = usePlan(archiveId, options);
  const dest = useDestination(status.state === "connected" ? status.hello.export_dir : "", earlier?.folder);
  // The dates came from the library, so the time zone of last time was put aside: see `recallFor`.
  const usualZone = useMemo(
    () => ((startWith.filter.start || startWith.filter.end) ? recall(catalog, choices.purpose).time_zone : null),
    [catalog, choices.purpose, startWith.filter],
  );

  const has = (f: ExportFormat) => choices.formats.includes(f);
  const changed = !isUsual(catalog, choices);
  const wrongAt = (where: string) => (wrong?.where === where ? wrong.message : null);
  const field = (format: ExportFormat, name: string) => {
    const info = formatInfo(catalog, format)?.settings.find((s) => s.name === name);
    if (!info || !applies(catalog, choices, format, name)) return null;
    return (
      <SettingField
        key={`${format}.${name}`}
        format={format}
        info={info}
        value={settingValue(catalog, choices, format, name)}
        onChange={(v) => setChoices((c) => withSetting(catalog, c, format, name, v))}
        error={wrongAt(`settings.${format}.${name}`)}
      />
    );
  };

  const nothing = plan?.messages === 0;
  // What is counted has to be what is saved, so there is no saving before the count for these very options is there.
  const ready = Boolean(plan) && !busy && !wrong && !nothing;

  async function start() {
    if (!ready) return;
    setRefused(null);
    try {
      await getClient().call("export.start", { archive_id: archiveId, options, ...(dest.path && { destination: dest.path }) });
      remember(choices, dest.path, startWith.filter);
      draft.current = { choices, scope, filter, folder: dest.path };
      onJob({ name: "running", fraction: 0, message: "Preparing", stopping: false });
    } catch (e) {
      if (e instanceof HelperError) setRefused(explain(e.code, e.data.hint, e.message));
    }
  }

  const caseFields = asksForCase(choices)
    ? CASE_SETTINGS.map((s) => s.split(".") as [ExportFormat, string]).filter(([f]) => has(f)).map(([f, name]) => field(f, name)).filter(Boolean)
    : [];
  const preview = has("pdf") && plan && !nothing && !wrong && (
    <PdfPreview archiveId={archiveId} options={options} threadId={current?.id} conversations={plan.conversations} />
  );

  return (
    <form
      className="export-form"
      onSubmit={(e) => {
        e.preventDefault();
        void start();
      }}
    >
      <header className="export-head">
        <h2 id="export-title" tabIndex={-1} data-focus>
          Save to this computer
        </h2>
      </header>

      <div className="export-body">
        <div className="export-choices">
          {job.name === "failed" && <Notice explanation={job.explanation} />}
          {job.name === "stopped" && (
            <p className="notice" role="status">
              <strong>Stopped</strong>
              What was written so far was removed.
            </p>
          )}

          <fieldset className="choices purposes">
            <legend>What is it for?</legend>
            {catalog.purposes.map((p) => (
              <label key={p.name} className="choice">
                <input type="radio" name="purpose" checked={choices.purpose === p.name} onChange={() => setChoices((c) => purposes.switch(catalog, c, p.name))} />
                <div>
                  <span>{p.label}</span>
                  <small>{p.detail}</small>
                </div>
              </label>
            ))}
          </fieldset>

          <fieldset className="choices">
            <legend>Which messages?</legend>
            <div className="scopes">
              <ScopeChoice value="all" scope={scope} onChange={setScope}>
                All {count(threads.length, "conversation")}
              </ScopeChoice>
              {current && (
                <ScopeChoice value="current" scope={scope} onChange={setScope}>
                  Only {current.title}
                </ScopeChoice>
              )}
              {pickedThreads.length > 0 && (
                <ScopeChoice value="threads" scope={scope} onChange={setScope}>
                  The {count(pickedThreads.length, "conversation")} you chose
                </ScopeChoice>
              )}
              {pickedMessages.length > 0 && (
                <ScopeChoice value="messages" scope={scope} onChange={setScope}>
                  The {count(pickedMessages.length, "message")} you chose
                </ScopeChoice>
              )}
            </div>
            {pickedThreads.length === 0 && pickedMessages.length === 0 && (
              <p className="hint">To choose several conversations, or single messages, close this and press Select.</p>
            )}
            {scope !== "messages" && (
              <>
                <DateFields filter={filter} onChange={setFilter} error={wrong && { where: wrong.where.replace("selection.", ""), message: wrong.message }} />
                {usualZone && !choices.time_zone && (filter.start || filter.end) && (
                  <p className="hint">These are days and times of this computer's time zone, as in your search. Last time you saved in {usualZone}. You can choose that under Advanced.</p>
                )}
                <details className="more" open={moreFilters} onToggle={(e) => setMoreFilters(e.currentTarget.open)}>
                  <summary>
                    People, words and attachments <Badge n={limits({ ...filter, start: "", end: "" })} />
                  </summary>
                  <div className="more-body">
                    <div className="setting">
                      <label htmlFor="export-search">Only messages with these words</label>
                      <input
                        id="export-search"
                        className="field"
                        type="search"
                        value={filter.search}
                        aria-invalid={wrong?.where.startsWith("selection.search") || undefined}
                        aria-describedby="export-search-help"
                        onChange={(e) => setFilter({ ...filter, search: e.target.value })}
                      />
                      <small id="export-search-help">
                        {wrong?.where.startsWith("selection.search") ? <span className="field-error">{wrong.message}</span> : "All words must be there. Also: \"exact words\", dinner OR lunch, NOT work, din*"}
                      </small>
                    </div>
                    <FilterFields filter={filter} facets={facets} onChange={setFilter} />
                  </div>
                </details>
                {limits(filter) > 0 && (
                  <button type="button" className="btn-link clear" onClick={() => setFilter(NO_FILTER)}>
                    Clear dates and filters
                  </button>
                )}
              </>
            )}
          </fieldset>

          <label className="choice">
            <input type="checkbox" checked={choices.include_attachments} onChange={(e) => setChoices({ ...choices, include_attachments: e.target.checked })} />
            <div>
              <span>Include photos and files</span>
              <small>
                The originals, in a folder next to the export.
                {plan && plan.attachments.on_device > 0 && ` ${count(plan.attachments.on_device, "file")}, ${bytes(plan.attachments.bytes) || "0 B"}.`}
              </small>
            </div>
          </label>

          {caseFields.length > 0 && (
            <fieldset className="choices">
              <legend>Case details</legend>
              <p className="hint">Written as you type them. All of it can stay empty.</p>
              <div className="settings">{caseFields}</div>
            </fieldset>
          )}

          <Destination dest={dest} need={plan && choices.include_attachments ? plan.attachments.bytes * (has("evidence") && settingValue(catalog, choices, "evidence", "package") ? 2 : 1) : 0} />

          <details className="more advanced">
            <summary>
              Advanced <span className="unit">formats, layout, time zone</span>
            </summary>
            <div className="more-body">
              <fieldset className="choices formats">
                <legend>Formats</legend>
                {catalog.formats
                  .filter((f) => f.available)
                  .map((f) => (
                    <label key={f.name} className="choice">
                      <input
                        type="checkbox"
                        checked={has(f.name)}
                        onChange={(e) => setChoices({ ...choices, formats: e.target.checked ? [...choices.formats, f.name] : choices.formats.filter((x) => x !== f.name) })}
                      />
                      <div>
                        <span>{f.label}</span>
                        <small>{f.detail}</small>
                      </div>
                    </label>
                  ))}
              </fieldset>

              <fieldset className="choices">
                <legend>Times</legend>
                <div className="settings">
                  <div className="setting">
                    <label htmlFor="export-zone">Time zone</label>
                    <select id="export-zone" className="field" value={choices.time_zone ?? ""} onChange={(e) => setChoices({ ...choices, time_zone: e.target.value || null })}>
                      <option value="">This computer's{plan && !choices.time_zone ? ` (${plan.time_zone})` : ""}</option>
                      {zones(choices.time_zone).map((z) => (
                        <option key={z}>{z}</option>
                      ))}
                    </select>
                    {wrongAt("time_zone") && <small className="field-error">{wrongAt("time_zone")}</small>}
                  </div>
                  <div className="setting">
                    <label htmlFor="export-clock">Clock</label>
                    <select id="export-clock" className="field" value={choices.clock} onChange={(e) => setChoices({ ...choices, clock: e.target.value === "24" ? 24 : 12 })}>
                      <option value={12}>5:30 PM</option>
                      <option value={24}>17:30</option>
                    </select>
                  </div>
                </div>
              </fieldset>

              {catalog.formats
                .filter((f) => has(f.name) && f.settings.length > 0)
                .map((f) => (
                  <details key={f.name} className="more">
                    <summary>{f.label}</summary>
                    <div className="more-body">
                      {(SETTING_GROUPS[f.name] ?? [{ title: "", names: f.settings.map((s) => s.name) }]).map((g) => (
                        <fieldset key={g.title} className="choices" aria-label={g.title ? undefined : f.label}>
                          {g.title && <legend>{g.title}</legend>}
                          <div className="settings">{g.names.map((n) => field(f.name, n))}</div>
                        </fieldset>
                      ))}
                    </div>
                  </details>
                ))}
            </div>
          </details>

          <p className="hint">
            {changed && (
              <>
                You changed the usual choices for “{purposeOf(catalog, choices.purpose).label}”.{" "}
                <button type="button" className="btn-link" onClick={() => setChoices((c) => usualAgain(catalog, c))}>
                  Put them back
                </button>
                .{" "}
              </>
            )}
            Your choices are remembered on this computer, but never the messages, dates, people or case details.
          </p>
        </div>

        <aside className="export-side" aria-label="What will be saved">
          <Summary plan={plan} wrong={wrong} busy={busy} choices={choices} catalog={catalog} />
          {wide || previewAsked
            ? preview
            : has("pdf") && !nothing && !wrong && (
                <button type="button" className="btn btn-quiet" onClick={() => setPreviewAsked(true)}>
                  Preview the PDF
                </button>
              )}
        </aside>
      </div>

      <footer className="export-foot">
        {refused && <Notice explanation={refused} />}
        <div className="sheet-actions">
          <button type="button" className="btn btn-quiet" onClick={close}>
            Cancel
          </button>
          <button className="btn btn-primary" disabled={!ready || choices.formats.length === 0}>
            {busy ? "Counting…" : ready && plan ? `Save ${count(plan.messages, "message")}` : "Save"}
          </button>
        </div>
      </footer>
    </form>
  );
}

const Badge = ({ n }: { n: number }) => (n ? <span className="badge" aria-label={`${n} in use`}>{n}</span> : null);

function ScopeChoice({ value, scope, onChange, children }: { value: Scope; scope: Scope; onChange: (s: Scope) => void; children: ReactNode }) {
  return (
    <label className="choice">
      <input type="radio" name="scope" checked={scope === value} onChange={() => onChange(value)} />
      <span>{children}</span>
    </label>
  );
}

let allZones: string[] | null = null;
function zones(chosen: string | null): string[] {
  allZones ??= [...new Set([ZONE, "UTC", ...Intl.supportedValuesOf("timeZone")])].sort();
  return chosen && !allZones.includes(chosen) ? [chosen, ...allZones] : allZones;
}

/** Counts what an export with these options would save, and finds out whether they fit together. While `busy`, the
 *  answer is still that to the options before. */
function usePlan(archiveId: string, options: object): { plan: ExportPlan | null; wrong: Wrong | null; busy: boolean } {
  const [state, setState] = useState<{ plan: ExportPlan | null; wrong: Wrong | null; answers: string | null }>({ plan: null, wrong: null, answers: null });
  const wanted = JSON.stringify(options);
  const question = `${archiveId} ${wanted}`;
  useEffect(() => {
    let alive = true; // an answer to an earlier question must not replace a later one
    const id = setTimeout(() => {
      getClient()
        .call("export.preview", { archive_id: archiveId, options: JSON.parse(wanted) })
        .then(
          (plan) => alive && setState({ plan, wrong: null, answers: question }),
          (e) => {
            if (!alive) return;
            const err = e instanceof HelperError ? e : new HelperError({ code: "internal", message: String(e) });
            const where = String(err.data.where ?? "");
            const name = nameOf(where);
            const explanation = explain(err.code, undefined, name ? `${name}: ${err.message}` : err.message);
            setState({ plan: null, wrong: { where, message: err.message, explanation }, answers: question });
          },
        );
    }, 250);
    return () => {
      alive = false;
      clearTimeout(id);
    };
  }, [archiveId, wanted, question]);
  return { plan: state.plan, wrong: state.wrong, busy: state.answers !== question };
}

function Summary({ plan, wrong, busy, choices, catalog }: { plan: ExportPlan | null; wrong: Wrong | null; busy: boolean; choices: Choices; catalog: OptionsCatalog }) {
  const first = plan?.threads.reduce<number | null>((n, t) => (t.first_ts && (!n || t.first_ts < n) ? t.first_ts : n), null);
  const last = plan?.threads.reduce<number | null>((n, t) => (t.last_ts && (!n || t.last_ts > n) ? t.last_ts : n), null);
  return (
    <section className="summary" aria-live="polite" aria-busy={busy} data-busy={busy}>
      {wrong && <Notice explanation={wrong.explanation} />}
      {!wrong && !plan && <p className="hint">Counting…</p>}
      {!wrong && plan && (
        <>
          <p className="total">
            {plan.messages.toLocaleString()} <small>{plan.messages === 1 ? "message" : "messages"}</small>
          </p>
          {plan.messages === 0 ? (
            <p>No message matches. Choose other dates, or fewer filters.</p>
          ) : (
            <p>
              in {count(plan.conversations, "conversation")}
              {first && last ? `, ${span(first, last)}` : ""}
            </p>
          )}
          <ul>
            {plan.left_out > 0 && <li>{count(plan.left_out, "other message")} {plan.left_out === 1 ? "is" : "are"} left out by your choices</li>}
            {(plan.unjudged_lines ?? []).map((line) => (
              <li key={line}>{line.replace(/\.$/, "")}</li>
            ))}
            {plan.attachments.missing > 0 && <li>{count(plan.attachments.missing, "attachment")} can't be saved, because {plan.attachments.missing === 1 ? "its file isn't" : "their files aren't"} on this computer. The export says which</li>}
            <li>As {choices.formats.map((f) => formatInfo(catalog, f)?.label ?? f).join(", ") || "nothing yet: choose a format"}</li>
          </ul>
        </>
      )}
    </section>
  );
}

interface Dest {
  path: string;
  cloud: boolean;
  free: number | null;
  /** The folder is there. One that somebody chose before may be on a disk that isn't connected now. */
  exists: boolean;
  choose: () => void;
}

/** `chosen`: the folder of an export that didn't finish, to go on from. */
function useDestination(defaultDir: string, chosen?: string): Dest {
  const [found, setFound] = useState({ path: chosen ?? rememberedFolder() ?? defaultDir, cloud: false, free: null as number | null, exists: true });
  const path = found.path || defaultDir;
  useEffect(() => {
    if (!path) return;
    let alive = true;
    getClient().call("export.check_folder", { path }).then(
      (r) => alive && setFound({ path: r.path, cloud: r.cloud_synced, free: r.free ?? null, exists: r.exists }),
      () => {},
    );
    return () => {
      alive = false;
    };
  }, [path]);
  return {
    ...found,
    exists: found.exists || path === defaultDir, // Unbubble's own folder is made without a word
    path,
    choose: () =>
      void getClient()
        .call("export.choose_folder", { initial: path }, 30 * 60_000)
        .then((r) => r.path && setFound({ path: r.path, cloud: Boolean(r.cloud_synced), free: null, exists: true }), () => {}),
  };
}

function Destination({ dest, need }: { dest: Dest; need: number }) {
  return (
    <div className="choices">
      <div className="dest">
        <div>
          <span className="dest-label">Save to</span>
          <span className="path" title={dest.path}>
            {dest.path}
          </span>
        </div>
        <button type="button" className="btn btn-quiet" onClick={dest.choose}>
          Change…
        </button>
      </div>
      {!dest.exists && (
        <p className="notice" role="note">
          <strong>This folder isn't there now</strong>
          Unbubble will make it. If it is on another disk, connect that first.
        </p>
      )}
      {dest.cloud && (
        <p className="notice" role="note">
          <strong>This folder syncs to the cloud</strong>
          Your messages would be uploaded there. Choose another folder to keep them only on this computer.
        </p>
      )}
      {dest.free !== null && need > dest.free * 0.95 && (
        <p className="notice" data-tone="error" role="note">
          <strong>There may not be enough space</strong>
          The photos and files alone take {bytes(need)}, and {bytes(dest.free) || "nothing"} is free.
        </p>
      )}
    </div>
  );
}
