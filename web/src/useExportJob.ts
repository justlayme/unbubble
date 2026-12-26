import { useCallback, useEffect, useRef, useState } from "react";
import type { ExportSaved, LastExport, ServerEvent } from "./connect/protocol";
import { explain, type Explanation } from "./copy";
import { getClient, useConnectStatus, useHelperEvents } from "./useHelper";

/** An export that ended. The helper keeps it until it is told, with `id`, that somebody has seen it. */
interface Ended {
  id?: string;
  archiveId?: string;
}

export type ExportJob =
  | { name: "idle" }
  | { name: "running"; fraction: number; message: string; stopping: boolean }
  | ({ name: "saved"; result: ExportSaved } & Ended)
  | ({ name: "failed"; explanation: Explanation } & Ended)
  | ({ name: "stopped" } & Ended);

function ended(e: Omit<LastExport, "id">, id?: string): ExportJob {
  switch (e.event) {
    case "export.saved": {
      const result = e.data as ExportSaved;
      return { name: "saved", result, id, archiveId: result.archive_id };
    }
    case "export.failed":
      return { name: "failed", explanation: { title: "The export didn't finish", body: String((e.data as { message?: string }).message ?? "") }, id };
    case "export.cancelled":
      return { name: "stopped", id };
  }
}

/** The export that runs in the helper. It goes on when the dialog or even the page is closed, and is found
 *  again here; so is the result of one that ended while no page was open. */
export function useExportJob(): [ExportJob, (job: ExportJob) => void] {
  const status = useConnectStatus();
  const [job, setJob] = useState<ExportJob>({ name: "idle" });
  const now = useRef(job);
  now.current = job;

  useEffect(() => {
    if (status.state !== "connected") {
      setJob((j) => (j.name === "running" ? { name: "failed", explanation: explain("disconnected") } : j));
      return;
    }
    // The greeting of the connection may be old by now, so ask again.
    let alive = true;
    getClient().call("hello", { client: "web" }).then((hello) => {
      if (!alive) return;
      const { job: runs, last_export: last } = hello;
      if (runs?.kind === "export") {
        const at = runs.last?.event === "export.progress" ? runs.last.data : { fraction: 0, message: "Saving" };
        setJob((j) => (j.name === "running" ? { ...j, stopping: j.stopping || Boolean(runs.stopping) } : { name: "running", ...at, stopping: Boolean(runs.stopping) }));
      } else if (last) {
        // What this page shows already stays, unless it only knows that the connection was lost.
        setJob((j) => (j.name === "idle" || j.name === "running" || (j.name === "failed" && !j.id) ? ended(last, last.id) : j));
      }
    }, () => {});
    return () => {
      alive = false;
    };
  }, [status]);

  useHelperEvents(
    useCallback((e: ServerEvent) => {
      switch (e.event) {
        case "export.progress":
          setJob((j) => ({ name: "running", ...e.data, stopping: j.name === "running" && j.stopping }));
          break;
        case "export.saved":
        case "export.failed":
        case "export.cancelled":
          setJob(ended(e, e.data.export_id));
          break;
      }
    }, []),
  );

  const change = useCallback((next: ExportJob) => {
    const j = now.current;
    // Whoever goes on from a result has seen it.
    if ("id" in j && j.id && (next.name === "idle" || next.name === "running")) void getClient().call("export.acknowledge", { export_id: j.id }).catch(() => {});
    setJob(next);
  }, []);
  return [job, change];
}
