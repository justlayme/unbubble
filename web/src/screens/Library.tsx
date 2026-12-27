import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { HelperError, type FindPage, type OptionsCatalog, type SearchHit, type Selection, type Summary, type Thread } from "../connect/protocol";
import { explain, type Explanation } from "../copy";
import { limits, NO_FILTER, searchToSave, toSelection, type Filter } from "../exportChoices";
import { count, span, threadDate } from "../format";
import { getClient, useConnectStatus } from "../useHelper";
import { Latest } from "../latest";
import { useExportJob } from "../useExportJob";
import { Conversation } from "../components/Conversation";
import { ExportDialog, type StartWith } from "../components/ExportDialog";
import { DateFields, FilterFields, type Facets } from "../components/FilterFields";
import { Notice } from "../components/Notice";
import { LegacyExportDialog } from "../components/LegacyExportDialog";

export interface UploadPayload {
  thread: Thread;
  messages: unknown[];
  source: { device: string; exported_at: number };
}

interface Props {
  archiveId: string;
  onBack: () => void;
  /** Come here for the export that runs or ended, not only for the messages. */
  showExport?: boolean;
  onUpload?: (payload: UploadPayload) => void | Promise<void>;
  uploadLabel?: string;
}

function Snippet({ text }: { text: string }) {
  // The helper marks matched terms with \u0002 … \u0003.
  const parts = text.split(/(\u0002[^\u0003]*\u0003)/g);
  return (
    <>
      {parts.map((p, i) => (p.startsWith("\u0002") ? <mark key={i}>{p.slice(1, -1)}</mark> : p))}
    </>
  );
}

/** One letter finds nearly everything, except where a letter is a word. */
const searchable = (q: string) => q.length > 1 || /[^\u0000-\u024f]/.test(q);
const PAGE = 100;
const NONE: Thread[] = [];

interface Results {
  hits: SearchHit[];
  total: number;
  next: [number, number] | null;
  /** What was searched for, as the helper read it: "Save these" saves exactly this. */
  selection: Selection | null;
  zone: string | null;
  /** The question, to tell an answer to what is asked now from one to what was asked before. */
  answers: string;
}

/** The messages that match, page by page. */
function useResults(archiveId: string, filter: Filter, threadId: number | null, sort: "newest" | "oldest", full: boolean) {
  const [results, setResults] = useState<Results | null>(null);
  const [error, setError] = useState<{ where: string; message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const search = searchable(filter.search.trim()) ? filter.search : "";
  const wanted = useMemo(() => {
    const f = { ...filter, search };
    return limits(f) ? JSON.stringify(toSelection(f, threadId !== null ? { threads: [threadId] } : {})) : null;
  }, [filter, search, threadId]);
  // Everything that decides which messages are found, and in which order.
  const question = wanted && JSON.stringify([archiveId, full, sort, wanted]);
  const latest = useRef(new Latest()).current;

  const ask = useCallback(
    (after: [number, number] | null, delay = 0) => {
      if (wanted === null || question === null) return;
      const selection = JSON.parse(wanted) as Selection;
      setBusy(true);
      latest.ask(
        async (): Promise<Pick<FindPage, "hits" | "total" | "next"> & Partial<FindPage>> => {
          if (full) return getClient().call("archive.find", { archive_id: archiveId, selection, sort, limit: PAGE, after, typing: true });
          const hits = await getClient().call("archive.search", { archive_id: archiveId, query: selection.search ?? "" });
          return { hits: hits as FindPage["hits"], total: hits.length, next: null };
        },
        (page) => {
          setResults((r) => ({
            hits: after && r ? [...r.hits, ...page.hits] : page.hits, total: page.total, next: page.next, selection: page.selection ?? null, zone: page.time_zone ?? null, answers: question,
          }));
          setError(null);
          setBusy(false);
        },
        (e) => {
          setResults(null);
          if (e instanceof HelperError) setError({ where: String(e.data.where ?? ""), message: e.code === "bad_query" || e.data.where ? e.message : explain(e.code, undefined, e.message).body });
          setBusy(false);
        },
        delay,
      );
    },
    [archiveId, wanted, question, sort, full, latest],
  );

  useEffect(() => {
    if (wanted === null) {
      setResults(null);
      setError(null);
      setBusy(false);
      return;
    }
    ask(null, 180);
    // What is on its way answers another question than the next one.
    return () => latest.stop();
  }, [ask, wanted, latest]);

  const answered = results !== null && results.answers === question;
  return { results, error, busy, answered, more: () => answered && ask(results.next) };
}

type Picking = "conversations" | "messages";

export function Library({ archiveId, onBack, showExport, onUpload, uploadLabel = "Upload" }: Props) {
  const client = getClient();
  const status = useConnectStatus();
  const full = status.state === "connected" && Boolean(status.hello.features?.includes("export-options"));
  const [summary, setSummary] = useState<Summary | null>(null);
  const [threads, setThreads] = useState<Thread[] | null>(null);
  const [loadError, setLoadError] = useState<Explanation | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState<Thread | null>(null);
  const [anchor, setAnchor] = useState<number | null>(null);
  const [filter, setFilter] = useState<Filter>(NO_FILTER);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [onlyHere, setOnlyHere] = useState(false);
  const [sort, setSort] = useState<"newest" | "oldest">("newest");
  const [facets, setFacets] = useState<Facets | null>(null);
  const [catalog, setCatalog] = useState<OptionsCatalog | null>(null);
  const [picking, setPicking] = useState<Picking | null>(null);
  const [pickedThreads, setPickedThreads] = useState<ReadonlySet<number>>(new Set());
  const [pickedMessages, setPickedMessages] = useState<ReadonlySet<number>>(new Set());
  const [exporting, setExporting] = useState<StartWith | null>(null);
  const [legacyOpen, setLegacyOpen] = useState(false);
  const [sending, setSending] = useState(false);
  const [job, setJob] = useExportJob();

  const threadId = onlyHere && selected ? selected.id : null;
  const { results, error, busy, answered, more } = useResults(archiveId, filter, threadId, sort, full);
  const query = filter.search.trim();
  const narrowed = limits({ ...filter, search: "" }) > 0;
  const inUse = limits({ ...filter, search: "" }) + (threadId !== null ? 1 : 0);
  // The filters could be hiding what somebody is looking for, so they are always in sight while in use.
  const searching = limits(filter) > 0;

  useEffect(() => {
    let alive = true;
    // Whatever can't be read is said once. An empty list would look as if there were no messages.
    const failed = (e: unknown) =>
      alive && setLoadError((was) => was ?? (e instanceof HelperError ? explain(e.code, e.data.hint, e.message) : explain("internal", undefined, String(e))));
    setLoadError(null);
    client.call("archive.summary", { archive_id: archiveId }).then((s) => alive && setSummary(s), failed);
    client.call("archive.threads", { archive_id: archiveId }).then((t) => {
      if (!alive) return;
      setThreads(t);
      if (window.matchMedia("(min-width: 761px)").matches) setSelected((s) => s ?? t[0] ?? null);
    }, failed);
    if (full) {
      client.call("export.formats", {}).then((c) => alive && setCatalog(c), failed);
      Promise.all([client.call("archive.counts", { archive_id: archiveId }), client.call("archive.facets", { archive_id: archiveId })]).then(
        ([counts, f]) =>
          alive && setFacets({ people: counts.people.filter((p) => p.messages > 0), you: counts.you, services: f.services, lines: f.lines ?? [], attachments: f.attachments }),
        failed,
      );
    }
    return () => {
      alive = false;
    };
  }, [client, archiveId, full, attempt]);

  // Once: whoever closes the dialog wants to be here.
  const shown = useRef(!showExport);
  useEffect(() => {
    if (shown.current || !catalog || job.name === "idle") return;
    shown.current = true;
    setExporting({ scope: "all", filter: NO_FILTER });
  }, [catalog, job.name]);

  const all = threads ?? NONE;
  const matching = useMemo(() => {
    const q = query.toLowerCase();
    if (!q) return narrowed ? [] : all; // "Only in" is about messages, and finds none by itself
    return all.filter(
      (t) => t.title.toLowerCase().includes(q) || t.participants.some((p) => p.addresses.some((a) => a.toLowerCase().includes(q))),
    );
  }, [all, query, narrowed]);

  function save(scope: StartWith["scope"], from: Filter = NO_FILTER) {
    if (full) setExporting({ scope, filter: from });
    else setLegacyOpen(true);
  }

  // What was looked for, as the helper read it. With other limits in use, what those leave out may have the words.
  const found = (): Filter => ({
    ...filter,
    search: searchToSave(searchable(query) ? query : "", answered && results ? { total: results.total, search: results.selection?.search } : null,
      inUse === 0 && !filter.search_in.length && matching.length > 0),
  });

  /** The main button starts with what is ticked and filtered on this screen. It can be changed in the dialog. */
  function saveWhatIsHere() {
    if (picking === "messages" ? pickedMessages.size : !pickedThreads.size && pickedMessages.size) save("messages");
    else if (pickedThreads.size) save("threads", found());
    else save(threadId !== null ? "current" : "all", found());
  }

  const togglePicked = (t: Thread) =>
    setPickedThreads((s) => {
      const n = new Set(s);
      if (!n.delete(t.id)) n.add(t.id);
      return n;
    });

  const pickMessages = useCallback((ids: number[], on: boolean) => {
    setPickedMessages((s) => {
      const n = new Set(s);
      for (const id of ids) on ? n.add(id) : n.delete(id);
      return n;
    });
  }, []);

  async function upload() {
    if (!selected || !onUpload) return;
    setSending(true);
    try {
      const dump = await client.call("archive.thread_dump", { archive_id: archiveId, thread_id: selected.id }, 600_000);
      await onUpload({
        thread: dump.thread,
        messages: dump.messages,
        source: { device: summary?.device_name ?? summary?.label ?? "iPhone", exported_at: summary?.created ?? Date.now() },
      });
    } catch (e) {
      if (e instanceof HelperError) alert(e.message);
    } finally {
      setSending(false);
    }
  }

  const threadIds = useMemo(() => [...pickedThreads], [pickedThreads]);
  const messageIds = useMemo(() => [...pickedMessages], [pickedMessages]);
  const stats = summary?.stats as { messages?: number; threads?: number; first_ts?: number; last_ts?: number } | undefined;
  const picked = picking === "messages" ? pickedMessages.size : pickedThreads.size;
  const allShownPicked = matching.length > 0 && matching.every((t) => pickedThreads.has(t.id));

  return (
    <div className="library" data-open={selected ? "true" : "false"}>
      <header className="lib-head">
        <div>
          <button className="btn-link" onClick={onBack}>
            All exports
          </button>
          <h1 style={{ marginTop: 8 }}>{summary?.device_name ?? summary?.label ?? "Messages"}</h1>
          {stats && (
            <p className="meta">
              {count(stats.messages, "message")} in {count(stats.threads, "conversation")}
              {stats.first_ts ? `, ${span(stats.first_ts, stats.last_ts)}` : ""}
            </p>
          )}
        </div>
        <div className="tools">
          <input
            className="field"
            type="search"
            placeholder="Search names and every message"
            aria-label="Search names and every message"
            aria-invalid={error?.where.startsWith("search") || undefined}
            value={filter.search}
            onChange={(e) => setFilter({ ...filter, search: e.target.value })}
          />
          {full && (
            <>
              <button className="btn btn-quiet" aria-expanded={filtersOpen} aria-controls="filters" onClick={() => setFiltersOpen(!filtersOpen)}>
                Filters
                {inUse > 0 && (
                  <span className="badge" aria-label={`${inUse} in use`}>
                    {inUse}
                  </span>
                )}
              </button>
              <button className="btn btn-quiet" aria-pressed={picking !== null} onClick={() => setPicking(picking ? null : "conversations")}>
                Select
              </button>
            </>
          )}
          <button className="btn btn-primary" disabled={!threads || (full && !catalog)} onClick={saveWhatIsHere}>
            {!full || job.name === "idle" || job.name === "stopped"
              ? "Save to this computer"
              : job.name === "running"
                ? `Saving, ${Math.floor(job.fraction * 100)}%`
                : job.name === "saved"
                  ? "Saved: see the result"
                  : "Not finished: see why"}
          </button>
        </div>
      </header>

      <div className="lib-panels">
        {loadError && (
          <div className="lib-error">
            <Notice explanation={loadError} onRetry={() => setAttempt((n) => n + 1)} />
            <button className="btn btn-quiet" onClick={onBack}>
              Back to all exports
            </button>
          </div>
        )}
        {filtersOpen && (
          <section id="filters" className="filter-panel" aria-label="Filters">
            <DateFields filter={filter} onChange={setFilter} error={error} />
            <FilterFields filter={filter} facets={facets} onChange={setFilter} />
            <div className="row">
              {selected && (
                <label className="inline-check">
                  <input type="checkbox" checked={onlyHere} onChange={(e) => setOnlyHere(e.target.checked)} />
                  Only in {selected.title}
                </label>
              )}
              {inUse > 0 && (
                <button
                  className="btn-link"
                  onClick={() => {
                    setFilter({ ...NO_FILTER, search: filter.search });
                    setOnlyHere(false);
                  }}
                >
                  Clear filters
                </button>
              )}
            </div>
          </section>
        )}
        {picking && (
          <section className="pick-bar" aria-label="Select">
            <fieldset className="segments">
              <legend className="sr-only">Select</legend>
              {(["conversations", "messages"] as const).map((p) => (
                <label key={p}>
                  <input type="radio" name="picking" checked={picking === p} onChange={() => setPicking(p)} />
                  <span>{p === "conversations" ? "Conversations" : "Single messages"}</span>
                </label>
              ))}
            </fieldset>
            <span role="status">
              {picked ? `${count(picked, picking === "messages" ? "message" : "conversation")} chosen` : picking === "messages" ? "Open a conversation and tick messages. Shift-click ticks a range." : "Tick conversations in the list."}
            </span>
            <span className="row">
              {picking === "conversations" && matching.length > 1 && (
                <button
                  className="btn-link"
                  onClick={() =>
                    setPickedThreads((s) => {
                      const n = new Set(s);
                      for (const t of matching) allShownPicked ? n.delete(t.id) : n.add(t.id);
                      return n;
                    })
                  }
                >
                  {allShownPicked ? "Untick" : "Tick"} {searching ? "all shown" : "all"}
                </button>
              )}
              {picked > 0 && (
                <button className="btn-link" onClick={() => (picking === "messages" ? setPickedMessages(new Set()) : setPickedThreads(new Set()))}>
                  Clear
                </button>
              )}
              <button className="btn btn-quiet" onClick={() => setPicking(null)}>
                Close
              </button>
              <button className="btn btn-primary" disabled={!picked || !catalog} onClick={() => save(picking === "messages" ? "messages" : "threads")}>
                Save {picked ? count(picked, picking === "messages" ? "message" : "conversation") : "selection"}
              </button>
            </span>
          </section>
        )}
      </div>

      <div className="lib-body" hidden={!threads && loadError !== null}>
        <nav className="threads" aria-label="Conversations">
          {query && matching.length > 0 && <div className="group-label">{count(matching.length, "conversation")}</div>}
          <ul>
            {matching.map((t) => (
              <li key={t.id} data-picking={picking === "conversations"}>
                {picking === "conversations" && (
                  <input type="checkbox" aria-label={`Select ${t.title}`} checked={pickedThreads.has(t.id)} onChange={() => togglePicked(t)} />
                )}
                <button
                  aria-current={selected?.id === t.id && anchor === null}
                  onClick={() => {
                    setAnchor(null);
                    setSelected(t);
                  }}
                >
                  <span className="t-title">{t.title}</span>
                  <span className="t-date">{threadDate(t.last_ts)}</span>
                  <span className="t-sub">{t.last_preview ?? count(t.message_count, "message")}</span>
                </button>
              </li>
            ))}
          </ul>
          {error && searching && (
            <p className="field-error group-label" role="alert">
              {error.message}
            </p>
          )}
          <div className="sr-only" role="status">
            {searching && results && answered && !busy ? `${count(results.total, "message")} found` : ""}
          </div>
          {results && results.hits.length > 0 && (
            <>
              <div className="group-label found">
                <span>
                  {count(results.total, "message")}
                  {!full && results.total === 100 ? "+" : ""}
                </span>
                {full && (
                  <span className="row">
                    <button className="btn-link" onClick={() => setSort(sort === "newest" ? "oldest" : "newest")}>
                      {sort === "newest" ? "Newest first" : "Oldest first"}
                    </button>
                    <button
                      className="btn-link"
                      disabled={!catalog || !answered}
                      onClick={() => save(threadId !== null ? "current" : "all", found())}
                    >
                      Save these
                    </button>
                  </span>
                )}
              </div>
              <ul>
                {results.hits.map((h) => (
                  <li key={h.id} data-picking={picking === "messages"}>
                    {picking === "messages" && (
                      <input
                        type="checkbox"
                        aria-label={`Select the message from ${h.sender}`}
                        disabled={!answered}
                        checked={pickedMessages.has(h.id)}
                        onChange={(e) => pickMessages([h.id], e.target.checked)}
                      />
                    )}
                    <button
                      aria-current={anchor === h.id}
                      onClick={() => {
                        setSelected(all.find((t) => t.id === h.thread_id) ?? null);
                        setAnchor(h.id);
                      }}
                    >
                      <span className="t-title">{h.thread_title}</span>
                      <span className="t-date">{threadDate(h.ts)}</span>
                      <span className="t-sub hit">
                        {h.sender}: <Snippet text={h.snippet} />
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              {results.next && (
                <button className="more-hits" disabled={busy || !answered} onClick={more}>
                  {busy ? "Loading…" : `Show more (${(results.total - results.hits.length).toLocaleString()} left)`}
                </button>
              )}
            </>
          )}
          {searching && !busy && !error && matching.length === 0 && results?.hits.length === 0 && (
            <p className="empty" style={{ padding: "40px 12px" }}>
              {query && inUse ? `Nothing matches “${query}” with these filters.` : query ? `Nothing matches “${query}”.` : "No message matches these filters."}
            </p>
          )}
        </nav>

        {selected ? (
          <Conversation
            key={`${selected.id}:${anchor ?? "latest"}`}
            archiveId={archiveId}
            thread={selected}
            anchorId={anchor}
            onBack={() => setSelected(null)}
            onJumpToLatest={() => setAnchor(null)}
            picked={picking === "messages" ? pickedMessages : null}
            onPick={pickMessages}
            actions={
              onUpload ? (
                <button className="btn btn-quiet" disabled={sending} onClick={upload}>
                  {sending ? "Uploading…" : uploadLabel}
                </button>
              ) : null
            }
          />
        ) : (
          <div className="convo">
            <div className="empty">
              <strong>Choose a conversation</strong>
              Everything stays on this computer until you choose to save or share it.
            </div>
          </div>
        )}
      </div>

      {catalog && (
        <ExportDialog
          open={exporting !== null}
          startWith={exporting ?? { scope: "all", filter: NO_FILTER }}
          archiveId={archiveId}
          catalog={catalog}
          facets={facets}
          current={selected}
          threads={all}
          pickedThreads={threadIds}
          pickedMessages={messageIds}
          job={job}
          onJob={setJob}
          onClose={() => setExporting(null)}
        />
      )}
      {!full && summary && (
        <LegacyExportDialog open={legacyOpen} archiveId={archiveId} current={selected} totalThreads={all.length} onClose={() => setLegacyOpen(false)} />
      )}
    </div>
  );
}
