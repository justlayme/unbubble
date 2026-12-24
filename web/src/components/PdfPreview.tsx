import { useEffect, useRef, useState } from "react";
import { HelperError, type ExportOptions, type PdfPreview as Found } from "../connect/protocol";
import { explain } from "../copy";
import { count } from "../format";
import { getClient } from "../useHelper";

const PAGES = 4;

interface Props {
  archiveId: string;
  options: ExportOptions;
  /** The conversation to show when each has a PDF of its own. */
  threadId?: number;
  conversations: number;
}

/** The real first pages, made by the code that writes the PDF. Shown by the browser's own viewer. */
export function PdfPreview({ archiveId, options, threadId, conversations }: Props) {
  const [shown, setShown] = useState<{ url: string; found: Found } | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const wanted = JSON.stringify(options);
  const last = useRef<string | null>(null);

  useEffect(() => {
    let alive = true;
    setBusy(true);
    const id = setTimeout(() => {
      getClient()
        .call("export.preview_pages", { archive_id: archiveId, options: JSON.parse(wanted) as ExportOptions, pages: PAGES, ...(threadId !== undefined && { thread_id: threadId }) })
        .then(
          (found) => {
            if (!alive) return;
            const data = Uint8Array.from(atob(found.pdf), (c) => c.charCodeAt(0));
            const url = URL.createObjectURL(new Blob([data], { type: "application/pdf" }));
            if (last.current) URL.revokeObjectURL(last.current);
            last.current = url;
            setShown({ url, found });
            setError(null);
            setBusy(false);
          },
          (e) => {
            if (!alive) return;
            setError(e instanceof HelperError ? explain(e.code, undefined, e.message).body : "The preview couldn't be made.");
            setBusy(false);
          },
        );
    }, 600);
    return () => {
      alive = false;
      clearTimeout(id);
    };
  }, [archiveId, wanted, threadId]);

  useEffect(() => () => {
    if (last.current) URL.revokeObjectURL(last.current);
  }, []);

  const found = shown?.found;
  return (
    <figure className="preview" aria-busy={busy}>
      <div className="paper" data-busy={busy}>
        {shown && !error && navigator.pdfViewerEnabled !== false && (
          // Not a stop for the Tab key: the viewer would hold on to it, before Save. The link below opens the same pages.
          <iframe tabIndex={-1} title={`Preview of the PDF${found?.conversation ? ` of ${found.conversation}` : ""}`} src={`${shown.url}#toolbar=0&navpanes=0&view=FitH`} />
        )}
        {!shown && !error && <p className="hint">Making a preview…</p>}
        {error && <p className="hint">{error}</p>}
      </div>
      {shown && !error && (
        <figcaption>
          {found?.more ? `The first ${count(found.pages, "page")}` : found?.pages === 1 ? "The only page" : `All ${count(found?.pages, "page")}`}
          {found?.conversation && conversations > 1 ? ` of the PDF of ${found.conversation}` : ""}
          {found?.more ? ". Totals that are only known at the end show as “…”. " : ". "}
          <a href={shown.url} target="_blank" rel="noreferrer">
            Open in a new tab
          </a>
        </figcaption>
      )}
    </figure>
  );
}
