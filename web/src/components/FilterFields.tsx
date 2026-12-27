import { useId, useState, type ReactNode } from "react";
import type { Facet, Person } from "../connect/protocol";
import { ATTACHMENT_COPY, SEARCH_IN_COPY } from "../exportCopy";
import type { Filter } from "../exportChoices";

/** What there is to filter by in one archive. */
export interface Facets {
  people: (Pick<Person, "id" | "name" | "addresses"> & { messages: number })[];
  you: number;
  services: Facet[];
  lines: Facet[];
  attachments: Facet[];
}

interface Props {
  filter: Filter;
  facets: Facets | null;
  onChange: (f: Filter) => void;
  /** The name of the part that the helper found wrong, and why. */
  error?: { where: string; message: string } | null;
}

export function DateFields({ filter, onChange, error }: Omit<Props, "facets">) {
  const id = useId();
  const wrong = error && (error.where === "start" || error.where === "end") ? error : null;
  return (
    <div className="dates">
      {(["start", "end"] as const).map((key) => (
        <div className="setting" key={key}>
          <label htmlFor={`${id}-${key}`}>{key === "start" ? "From" : "Up to and including"}</label>
          <input
            id={`${id}-${key}`}
            className="field"
            type="date"
            value={filter[key]}
            aria-invalid={wrong?.where === key || undefined}
            aria-describedby={wrong ? `${id}-error` : undefined}
            onChange={(e) => onChange({ ...filter, [key]: e.target.value })}
          />
        </div>
      ))}
      {wrong && (
        <small id={`${id}-error`} className="field-error" role="alert">
          {wrong.message}
        </small>
      )}
    </div>
  );
}

/** Everything but the words and the dates. A list with only one entry has nothing to choose and isn't shown. */
export function FilterFields({ filter, facets, onChange }: Props) {
  if (!facets) return <p className="hint">Loading…</p>;
  const files = facets.attachments.reduce((n, a) => n + a.messages, 0);
  const senders = [
    ...(facets.you ? [{ value: "me" as const, label: "You", detail: "", messages: facets.you }] : []),
    ...facets.people.map((p) => ({ value: p.id, label: p.name, detail: p.addresses.filter((a) => a !== p.name).join(", "), messages: p.messages })),
  ];
  return (
    <div className="filters">
      {senders.length > 1 && (
        <CheckList legend="Sent by" items={senders} chosen={filter.people} onChange={(people) => onChange({ ...filter, people })} />
      )}
      {files > 0 && (
        <CheckList
          legend="With attachments"
          items={[
            { value: "any" as const, label: ATTACHMENT_COPY.any },
            ...facets.attachments.map((a) => ({
              value: a.value as Filter["attachments"][number], label: ATTACHMENT_COPY[a.value as keyof typeof ATTACHMENT_COPY] ?? a.value, messages: a.messages,
            })),
          ]}
          chosen={filter.attachments}
          onChange={(attachments) => onChange({ ...filter, attachments })}
        />
      )}
      {facets.services.length > 1 && (
        <CheckList
          legend="Sent as"
          items={facets.services.map((s) => ({ value: s.value, label: s.value, messages: s.messages }))}
          chosen={filter.services}
          onChange={(services) => onChange({ ...filter, services })}
        />
      )}
      {facets.lines.length > 1 && (
        <CheckList
          legend="Your number or address"
          items={facets.lines.map((l) => ({ value: l.value, label: l.value, messages: l.messages }))}
          chosen={filter.lines}
          onChange={(lines) => onChange({ ...filter, lines })}
        />
      )}
      {filter.search.trim() && (
        <CheckList
          legend="Look for the words in"
          items={Object.entries(SEARCH_IN_COPY).map(([value, label]) => ({ value: value as keyof typeof SEARCH_IN_COPY, label }))}
          chosen={filter.search_in}
          onChange={(search_in) => onChange({ ...filter, search_in })}
        />
      )}
    </div>
  );
}

interface Item<T> {
  value: T;
  label: string;
  detail?: string;
  messages?: number;
}

const LONG = 8;

/** Nothing chosen means everything, which the legend says so that nobody has to guess. */
function CheckList<T extends string | number>({ legend, items, chosen, onChange }: {
  legend: ReactNode;
  items: Item<T>[];
  chosen: T[];
  onChange: (chosen: T[]) => void;
}) {
  const [find, setFind] = useState("");
  const q = find.trim().toLowerCase();
  const shown = q ? items.filter((i) => `${i.label} ${i.detail ?? ""}`.toLowerCase().includes(q) || chosen.includes(i.value)) : items;
  return (
    <fieldset className="checklist">
      <legend>
        {legend} <span className="unit">{chosen.length ? `${chosen.length} chosen` : "all"}</span>
      </legend>
      {items.length > LONG && (
        <input className="field" type="search" placeholder="Find a name or number" aria-label="Find a name or number" value={find} onChange={(e) => setFind(e.target.value)} />
      )}
      <div className="checks" data-long={items.length > LONG}>
        {shown.map((i) => (
          <label key={i.value}>
            <input
              type="checkbox"
              checked={chosen.includes(i.value)}
              onChange={(e) => onChange(e.target.checked ? [...chosen, i.value] : chosen.filter((x) => x !== i.value))}
            />
            <span>
              {i.label}
              {i.detail && <small>{i.detail}</small>}
            </span>
            {i.messages !== undefined && <span className="num">{i.messages.toLocaleString()}</span>}
          </label>
        ))}
        {shown.length === 0 && <p className="hint">Nobody by that name.</p>}
      </div>
    </fieldset>
  );
}
