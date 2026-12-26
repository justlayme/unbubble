import { useState } from "react";
import type { ExportProblem, ExportSaved, Platform } from "../connect/protocol";
import { count } from "../format";
import { getClient } from "../useHelper";
import { useVerify, VerifyResult } from "./Verify";

const SHOWN = 8;

function List({ items, total }: { items: ExportProblem[]; total: number }) {
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, SHOWN);
  return (
    <>
      <ul>
        {shown.map((p, i) => (
          <li key={i}>
            {p.what}
            {p.format ? ` (${p.format.toUpperCase()})` : ""}: {p.reason}
          </li>
        ))}
      </ul>
      {!all && items.length > SHOWN && (
        <button type="button" className="btn-link" onClick={() => setAll(true)}>
          Show {(items.length - SHOWN).toLocaleString()} more
        </button>
      )}
      {(all || items.length <= SHOWN) && total > items.length && <p>The other {(total - items.length).toLocaleString()} are in Export report.txt.</p>}
    </>
  );
}

function Hash({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="hash">
      <span className="dest-label">{label}</span>
      <code>{value}</code>
      <button
        type="button"
        className="btn-link"
        aria-live="polite"
        onClick={() => void navigator.clipboard?.writeText(value).then(() => setCopied(true), () => setCopied(false))}
      >
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}

/** What was really written, and everything that wasn't. */
export function ExportResult({ result, platform, onAgain, onDone }: { result: ExportSaved; platform: Platform; onAgain: () => void; onDone: () => void }) {
  const problems = result.problems ?? [];
  const problemCount = result.problem_count ?? problems.length;
  const limits = result.limits ?? [];
  const limitCount = result.limit_count ?? limits.length;
  const record = result.record;
  const { state: verified, check: verify } = useVerify();
  const incomplete = result.incomplete ?? [];
  const folderWord = platform === "windows" ? "File Explorer" : platform === "mac" ? "Finder" : "your files";
  return (
    <div className="sheet-body">
      <h2 id="export-title" tabIndex={-1} data-focus>
        {problemCount || incomplete.length ? "Saved, with gaps" : "Saved"}
      </h2>
      <p>
        {count(result.messages, "message")} in {count(result.conversations, "conversation")}
        {incomplete.length ? " were chosen, but not every format has all of them." : "."}
        {result.left_out ? ` Your choices left out ${count(result.left_out, "other message")}.` : ""}
      </p>
      {incomplete.length > 0 && (
        <div className="notice" data-tone="error" role="note">
          <strong>What was written</strong>
          <ul>
            {incomplete.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      )}
      {Boolean(result.missing_attachments) && (
        <p>
          {count(result.missing_attachments, "attachment")} couldn't be included, because {result.missing_attachments === 1 ? "its file wasn't" : "their files weren't"} on the
          device or in what was read from it. The export says which.
        </p>
      )}
      <p className="path">{result.path}</p>

      {problemCount > 0 && (
        <div className="notice" data-tone="error" role="note">
          <strong>{problemCount === 1 ? "One item couldn't be saved" : `${problemCount.toLocaleString()} items couldn't be saved`}</strong>
          The rest was written. Export report.txt, in the folder, names them too.
          <List items={problems} total={problemCount} />
        </div>
      )}
      {limitCount > 0 && (
        <details className="notice">
          <summary>{count(limitCount, "item")} saved differently from how the phone shows it</summary>
          <List items={limits} total={limitCount} />
        </details>
      )}
      {record && (
        <section className="notice" aria-labelledby="record-title">
          <strong id="record-title">Evidence record of {count(record.files, "file")}</strong>
          Note this SHA-256 somewhere else, such as in an email to yourself or your lawyer. It stands for the hashes of all files, so it can show later whether anything
          was changed. It doesn't show who made the export.
          <Hash label="SHA-256 of the list" value={record.sha256} />
          {record.package && record.package_sha256 && (
            <>
              <Hash label="SHA-256 of the ZIP" value={record.package_sha256} />
              <p className="path">{record.package}</p>
            </>
          )}
          {record.package_error && <p className="field-error">There is no ZIP: {record.package_error}</p>}
          <div className="actions">
            <button type="button" className="btn btn-quiet" disabled={verified.name === "checking"} onClick={() => void verify(result.path, record.sha256)}>
              Check the files now
            </button>
          </div>
        </section>
      )}
      <VerifyResult state={verified} />
      <div className="sheet-actions">
        <button type="button" className="btn btn-quiet" onClick={onAgain}>
          Save something else
        </button>
        <button type="button" className="btn btn-quiet" onClick={onDone}>
          Done
        </button>
        <button type="button" className="btn btn-primary" onClick={() => void getClient().call("export.reveal", { path: result.path }).catch(() => {})}>
          Show in {folderWord}
        </button>
      </div>
    </div>
  );
}
