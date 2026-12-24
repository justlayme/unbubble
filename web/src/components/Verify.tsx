import { useCallback, useEffect, useRef, useState } from "react";
import { HelperError, type ServerEvent, type Verification } from "../connect/protocol";
import { explain, type Explanation } from "../copy";
import { count } from "../format";
import { getClient, useHelperEvents } from "../useHelper";
import { Notice } from "./Notice";

type State = { name: "idle" } | { name: "checking"; fraction: number; message: string } | { name: "found"; found: Verification } | { name: "failed"; explanation: Explanation };

/** Runs a check of the files in an export against its list of hashes. */
export function useVerify(): [State, (path: string, expect?: string) => Promise<void>] {
  const [state, setState] = useState<State>({ name: "idle" });
  useHelperEvents(
    useCallback((e: ServerEvent) => {
      if (e.event === "verify.progress") setState((s) => (s.name === "checking" ? { name: "checking", ...e.data } : s));
    }, []),
  );
  const check = useCallback(async (path: string, expect?: string) => {
    setState({ name: "checking", fraction: 0, message: "Reading the list of hashes" });
    try {
      setState({ name: "found", found: await getClient().call("export.verify", { path, ...(expect && { expect }) }, 24 * 3600_000) });
    } catch (e) {
      if (e instanceof HelperError)
        setState({
          name: "failed",
          explanation: e.code === "bad_options" ? { title: "That isn't a SHA-256", body: e.message } : explain(e.code, undefined, e.message),
        });
    }
  }, []);
  return [state, check];
}

const KINDS = [
  ["changed", "changed since the list was made"],
  ["missing", "missing"],
  ["added", "not in the list"],
  ["renamed", "renamed"],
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
      <strong>{f.ok ? `All ${count(f.listed, "file")} match the list` : "These files aren't the ones the list was made from"}</strong>
      {f.ok
        ? "Nothing was changed, added, renamed or removed since the list was made."
        : `${count(f.matching, "file")} of ${f.listed.toLocaleString()} match.`}
      {f.as_expected === true && " The SHA-256 of the list is the expected one."}
      {f.as_expected === null && f.ok && " This can't show who made the list. For that, compare its SHA-256 with the one noted when the export was made."}
      {f.as_expected === false && (
        <p>
          <b>The SHA-256 is not the one you gave.</b> The list of this export has <code>{f.record_sha256}</code>.
        </p>
      )}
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
      {f.counts.system_files > 0 && <p>{count(f.counts.system_files, "file")} that computers add by themselves, such as .DS_Store, didn't count.</p>}
    </div>
  );
}

/** Checks an export from any time, on this computer. */
export function VerifyDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [path, setPath] = useState("");
  const [expect, setExpect] = useState("");
  const [state, check] = useVerify();

  useEffect(() => {
    if (open && !ref.current?.open) ref.current?.showModal();
  }, [open]);

  const choose = (what: "folder" | "zip") => {
    const asked =
      what === "folder" ? getClient().call("export.choose_folder", {}, 30 * 60_000) : getClient().call("export.choose_file", { kind: "zip" }, 30 * 60_000);
    void asked.then((r) => r.path && setPath(r.path), () => {});
  };

  return (
    <dialog ref={ref} className="sheet" onClose={onClose} aria-labelledby="verify-title">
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
          <input id="verify-expect" className="field mono" autoComplete="off" spellCheck={false} value={expect} onChange={(e) => setExpect(e.target.value)} />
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
