import { useCallback, useEffect, useState } from "react";
import type { ExportSaved, ServerEvent } from "./connect/protocol";
import { explain, type Explanation } from "./copy";
import { getClient, useConnectStatus, useHelperEvents } from "./useHelper";

export type ExportJob =
  | { name: "idle" }
  | { name: "running"; fraction: number; message: string; stopping: boolean }
  | { name: "saved"; result: ExportSaved }
  | { name: "failed"; explanation: Explanation }
  | { name: "stopped" };

/** The export that runs in the helper. It goes on when the dialog or even the page is closed, and is found again here. */
export function useExportJob(): [ExportJob, (job: ExportJob) => void] {
  const status = useConnectStatus();
  const [job, setJob] = useState<ExportJob>({ name: "idle" });

  useEffect(() => {
    if (status.state !== "connected") {
      setJob((j) => (j.name === "running" ? { name: "failed", explanation: explain("disconnected") } : j));
      return;
    }
    // The greeting of the connection may be old by now, so ask again.
    let alive = true;
    getClient().call("hello", { client: "web" }).then((hello) => {
      if (!alive || hello.job?.kind !== "export") return;
      const last = hello.job.last?.event === "export.progress" ? hello.job.last.data : { fraction: 0, message: "Saving" };
      setJob((j) => (j.name === "running" ? j : { name: "running", ...last, stopping: false }));
    }, () => {});
    return () => {
      alive = false;
    };
  }, [status.state]);

  useHelperEvents(
    useCallback((e: ServerEvent) => {
      switch (e.event) {
        case "export.progress":
          setJob((j) => ({ name: "running", ...e.data, stopping: j.name === "running" && j.stopping }));
          break;
        case "export.saved":
          setJob({ name: "saved", result: e.data });
          break;
        case "export.failed":
          setJob({ name: "failed", explanation: { title: "The export didn't finish", body: e.data.message } });
          break;
        case "export.cancelled":
          setJob({ name: "stopped" });
          break;
      }
    }, []),
  );
  return [job, setJob];
}
