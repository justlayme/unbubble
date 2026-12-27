import { useCallback, useEffect, useRef, useState } from "react";
import { HelperError, type ServerEvent, type Verification } from "../connect/protocol";
import { explain, type Explanation } from "../copy";
import { count } from "../format";
import { getClient, useHelperEvents } from "../useHelper";
import { Notice } from "./Notice";

type State = { name: "idle" } | { name: "checking"; fraction: number; message: string } | { name: "found"; found: Verification } | { name: "failed"; explanation: Explanation };

/** Runs a check of the files in an export against its list of hashes. `clear` forgets the result, and stops a
 *  check that still runs: what it finds would be about something that isn't on the screen any more. */
export function useVerify(): { state: State; check: (path: string, expect?: string) => Promise<void>; clear: () => void } {
  const [state, setState] = useState<State>({ name: "idle" });
  const turn = useRef(0);
  const running = useRef(false);
  /** The helper answers in order: once it has answered this, nothing about the check before can arrive any more. */
  const stopped = useRef<Promise<unknown>>(Promise.resolve());
  const listening = useRef(false);
  useHelperEvents(
    useCallback((e: ServerEvent) => {
      if (e.event === "verify.progress" && listening.current) setState((s) => (s.name === "checking" ? { name: "checking", ...e.data } : s));
    }, []),
  );
  const stop = useCallback(() => {
    turn.current++;
    if (!running.current) return;
    running.current = listening.current = false;
    const { status } = getClient();
    if (status.state === "connected" && status.hello.features?.includes("verify-cancel")) stopped.current = getClient().call("export.verify_cancel", {}).catch(() => {});
  }, []);
  const clear = useCallback(() => {
    stop();
    setState({ name: "idle" });
  }, [stop]);
  useEffect(() => stop, [stop]);
  const check = useCallback(async (path: string, expect?: string) => {
    const mine = ++turn.current;
    running.current = true;
    setState({ name: "checking", fraction: 0, message: "Reading the list of hashes" });
    await stopped.current;
    if (mine !== turn.current) return;
    listening.current = true;
    let next: State;
    try {
      next = { name: "found", found: await getClient().call("export.verify", { path, ...(expect && { expect }) }, 24 * 3600_000) };
    } catch (e) {
      const err = e instanceof HelperError ? e : new HelperError({ code: "internal", message: String(e) });
      next = { name: "failed", explanation: err.code === "bad_options" ? { title: "That isn't a SHA-256", body: err.message } : explain(err.code, undefined, err.message) };
    }
    if (mine !== turn.current) return;
    running.current = listening.current = false;
    setState(next);
  }, []);
  return { state, check, clear };
}

const KINDS = [
  ["changed", "changed since the list was made"],
  ["missing", "missing"],
  ["added", "not in the list"],
  ["renamed", "renamed"],
  ["system_files", "that computers add by themselves, not in the list and not counted as a difference"],
] as const;

export function VerifyResult({ state }: { state: State }) {
  if (state.name === "idle") return null;
  if (state.name === "checking")
    return (
      <div role="status" className="checking">
        <div className="track" aria-hidden="true">
          <i style={{ transform: `scaleX(${state.fraction})` }} />
        </div>
        <p className="hint">{state.message}…</p>
      </div>
    );
  if (state.name === "failed") return <Notice explanation={state.explanation} />;
  const f = state.found;
  const names = (kind: (typeof KINDS)[number][0]) =>
    kind === "renamed" ? f.renamed.map((r) => `${r.from}, now ${r.to}`) : kind === "changed" ? f.changed.map((c) => `${c.path}: ${c.reason}`) : f[kind];
  return (
    <div className="notice" role="status" data-tone={f.ok ? undefined : "error"}>
      <strong>{f.headline}</strong>
      <p>{f.about_hash}</p>
      <dl className="checked">
        <dt>Checked</dt>
        <dd className="path">{f.path}</dd>
        <dt>SHA-256 of the list in it</dt>
        <dd>
          <code>{f.record_sha256}</code>
        </dd>
        {f.package_sha256 && (
          <>
            <dt>SHA-256 of the ZIP</dt>
            <dd>
              <code>{f.package_sha256}</code>
            </dd>
          </>
        )}
      </dl>
      {f.record_problems.map((p) => (
        <p key={p}>{p}</p>
      ))}
      {KINDS.filter(([kind]) => f.counts[kind] > 0).map(([kind, words]) => (
        <details key={kind}>
          <summary>
            {count(f.counts[kind], "file")} {words}
          </summary>
          <ul>
            {names(kind).slice(0, 50).map((n) => (
              <li key={n}>{n}</li>
            ))}
            {f.counts[kind] > 50 && <li>and {(f.counts[kind] - 50).toLocaleString()} more</li>}
          </ul>
        </details>
      ))}
    </div>
  );
}

/** Checks an export from any time, on this computer. */
export function VerifyDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [path, setPath] = useState("");
  const [expect, setExpect] = useState("");
  const { state, check, clear } = useVerify();

  useEffect(() => {
    if (open && !ref.current?.open) ref.current?.showModal();
  }, [open]);

  const pick = (chosen: string) => {
    clear(); // a result is about the files and the hash it was asked for
    setPath(chosen);
  };
  const choose = (what: "folder" | "zip") => {
    const asked =
      what === "folder" ? getClient().call("export.choose_folder", {}, 30 * 60_000) : getClient().call("export.choose_file", { kind: "zip" }, 30 * 60_000);
    void asked.then((r) => r.path && pick(r.path), () => {});
  };

  return (
    <dialog
      ref={ref}
      className="sheet"
      aria-labelledby="verify-title"
      onClose={() => {
        clear();
        onClose();
      }}
    >
      <form
        className="sheet-body"
        onSubmit={(e) => {
          e.preventDefault();
          void check(path, expect.trim() || undefined);
        }}
      >
        <h2 id="verify-title">Check an export</h2>
        <p>
          An export with an evidence record has a list with the SHA-256 of every file. This compares the files with that list, and changes nothing.
        </p>
        <div className="setting">
          <span className="dest-label">Export folder or ZIP</span>
          <span className="path">{path || "None chosen"}</span>
          <div className="row">
            <button type="button" className="btn btn-quiet" onClick={() => choose("folder")}>
              Choose folder…
            </button>
            <button type="button" className="btn btn-quiet" onClick={() => choose("zip")}>
              Choose ZIP…
            </button>
          </div>
        </div>
        <div className="setting">
          <label htmlFor="verify-expect">SHA-256 that was noted, if there is one</label>
          <input
            id="verify-expect"
            className="field mono"
            autoComplete="off"
            spellCheck={false}
            value={expect}
            onChange={(e) => {
              clear();
              setExpect(e.target.value);
            }}
          />
        </div>
        <VerifyResult state={state} />
        <div className="sheet-actions">
          <button type="button" className="btn btn-quiet" onClick={() => ref.current?.close()}>
            Close
          </button>
          <button className="btn btn-primary" disabled={!path || state.name === "checking"}>
            Check
          </button>
        </div>
      </form>
    </dialog>
  );
}
