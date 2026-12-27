import { useCallback, useEffect, useRef, useState } from "react";
import type { ServerEvent } from "./connect/protocol";
import { connected, disconnected, doneWith, finished, first, idOf, outcome, progressed, wentOn, type ExportJob, type ExportJobs } from "./exportJobs";
import { getClient, useConnectStatus, useHelperEvents } from "./useHelper";

export type { ExportJob } from "./exportJobs";

/** What the helper was told that somebody has seen. An answer of it that is under way may still have it. */
const seen = new Set<string>();

/** The export that runs in the helper. It goes on when the dialog or even the page is closed, and is found
 *  again here; so are the results of those that ended while no page was open, one after the other. */
export function useExportJob(): [ExportJob, (job: ExportJob) => void] {
  const status = useConnectStatus();
  const [jobs, setJobs] = useState<ExportJobs>([]);
  const now = useRef(jobs);
  now.current = jobs;

  useEffect(() => {
    if (status.state !== "connected") {
      setJobs(disconnected);
      return;
    }
    // The greeting of the connection may be old by now, so ask again.
    let alive = true;
    getClient().call("hello", { client: "web" }).then((hello) => alive && setJobs((j) => connected(j, hello, seen)), () => {});
    return () => {
      alive = false;
    };
  }, [status]);

  useHelperEvents(
    useCallback((e: ServerEvent) => {
      switch (e.event) {
        case "export.progress":
          setJobs((j) => progressed(j, e.data));
          break;
        case "export.saved":
        case "export.failed":
        case "export.cancelled":
          setJobs((j) => finished(j, outcome(e, e.data.export_id)));
          break;
      }
    }, []),
  );

  const change = useCallback((next: ExportJob) => {
    const shown = first(now.current);
    for (const id of doneWith(now.current)) {
      if (id === idOf(next)) continue;
      seen.add(id);
      void getClient().call("export.acknowledge", { export_id: id }).catch(() => seen.delete(id));
    }
    setJobs((j) => wentOn(j, shown, next));
  }, []);
  return [first(jobs), change];
}
