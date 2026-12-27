import type { ExportSaved, Hello, LastExport } from "./connect/protocol";
import { explain, type Explanation } from "./copy";

/** An export that ended. The helper keeps it until it is told, with `id`, that somebody has seen it. */
interface Ended {
  id?: string;
  archiveId?: string;
}

type Running = { name: "running"; fraction: number; message: string; stopping: boolean };

export type ExportJob =
  | { name: "idle" }
  | Running
  | ({ name: "saved"; result: ExportSaved } & Ended)
  /** `lost`: the connection broke, so how it went on isn't known yet. */
  | ({ name: "failed"; explanation: Explanation; lost?: true } & Ended)
  | ({ name: "stopped" } & Ended);

/** What there is to show, the first one first: exports that ended and nobody has seen, and the one that
 *  runs, of which there is never more than one. Another page can start an export while this one still
 *  shows how the last one ended, so nothing here replaces something that wasn't seen. */
export type ExportJobs = readonly ExportJob[];

const idle: ExportJob = { name: "idle" };
/** A stopped export has no result to look at, so it doesn't keep anybody from the others. */
export const first = (jobs: ExportJobs): ExportJob => jobs.find((j) => j.name !== "stopped") ?? jobs[0] ?? idle;
export const idOf = (job: ExportJob): string | undefined => ("id" in job ? job.id : undefined);

export function outcome(e: Omit<LastExport, "id">, id?: string): ExportJob {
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

const isLost = (j: ExportJob) => j.name === "failed" && Boolean(j.lost);

/** Puts `now` where the export that runs is, or at the end. */
function instead(jobs: ExportJobs, now: ExportJob[]): ExportJobs {
  const at = jobs.findIndex((j) => j.name === "running" || isLost(j));
  return at < 0 ? [...jobs, ...now] : [...jobs.slice(0, at), ...now, ...jobs.slice(at + 1)];
}

export function progressed(jobs: ExportJobs, data: { fraction: number; message: string }): ExportJobs {
  const was = jobs.find((j): j is Running => j.name === "running");
  return instead(jobs, [{ name: "running", ...data, stopping: Boolean(was?.stopping) }]);
}

export function finished(jobs: ExportJobs, job: ExportJob): ExportJobs {
  const id = idOf(job);
  return id && jobs.some((j) => idOf(j) === id) ? jobs : instead(jobs, [job]);
}

export function disconnected(jobs: ExportJobs): ExportJobs {
  return jobs.some((j) => j.name === "running") ? instead(jobs, [{ name: "failed", explanation: explain("disconnected"), lost: true }]) : jobs;
}

/** Brings in what the helper knows when a page connects. `seen` are the ids that it was told about, perhaps just now. */
export function connected(jobs: ExportJobs, hello: Pick<Hello, "job" | "last_export" | "ended_exports">, seen: ReadonlySet<string>): ExportJobs {
  const known = new Set(jobs.map(idOf));
  const all = hello.ended_exports ?? (hello.last_export ? [hello.last_export] : []);
  const ended = all.filter((e) => !known.has(e.id) && !seen.has(e.id)).map((e) => outcome(e, e.id));
  const was = jobs.find((j): j is Running => j.name === "running");
  if (hello.job?.kind === "export") {
    const last = hello.job.last;
    const at = was ?? (last?.event === "export.progress" ? last.data : { fraction: 0, message: "Saving" });
    return instead(jobs, [...ended, { name: "running", fraction: at.fraction, message: at.message, stopping: Boolean(was?.stopping || hello.job.stopping) }]);
  }
  if (was) return [...jobs, ...ended]; // it was started after the helper answered
  return ended.length ? instead(jobs, ended) : jobs;
}

/** The ids of what nobody has to be shown again when somebody goes on from the first one: also of the stopped ones it came before. */
export const doneWith = (jobs: ExportJobs): string[] =>
  jobs.filter((j) => j === first(jobs) || j.name === "stopped").flatMap((j) => idOf(j) ?? []);

/** Somebody went on from `shown`: to the next that waits, to an export they just started, or to why it didn't start.
 *  More may have happened than they saw, so only what was shown goes, and the stopped ones. */
export function wentOn(jobs: ExportJobs, shown: ExportJob, next: ExportJob): ExportJobs {
  const at = jobs.findIndex((j) => j.name === shown.name && idOf(j) === idOf(shown));
  if (shown.name === "running" && at < 0) return jobs; // it ended just before they stopped it
  const rest = jobs.filter((j, i) => i !== at && j.name !== "stopped");
  if (next.name === "idle") return rest;
  return [next, ...(next.name === "running" ? rest.filter((j) => j.name !== "running") : rest)];
}
