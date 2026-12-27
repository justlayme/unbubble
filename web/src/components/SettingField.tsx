import { useEffect, useId, useState } from "react";
import type { ExportFormat, OptionInfo } from "../connect/protocol";
import { SETTING_COPY } from "../exportCopy";
import { getClient } from "../useHelper";

interface Props {
  format: ExportFormat;
  info: OptionInfo;
  value: unknown;
  /** Undefined puts the usual value back. */
  onChange: (value: unknown) => void;
  error?: string | null;
}

/** The control for one setting of a format, drawn from what the helper says about it. */
export function SettingField({ format, info, value, onChange, error }: Props) {
  const id = useId();
  const copy = SETTING_COPY[`${format}.${info.name}`] ?? { label: info.name.replaceAll("_", " "), help: info.help };
  const described = [copy.help && `${id}-help`, error && `${id}-error`].filter(Boolean).join(" ") || undefined;
  const shared = { id, "aria-describedby": described, "aria-invalid": error ? true : undefined };
  const named = (v: string | number) => copy.choices?.[v] ?? String(v);
  const notes = (
    <>
      {copy.help && <small id={`${id}-help`}>{copy.help}</small>}
      {error && (
        <small id={`${id}-error`} className="field-error" role="alert">
          {error.charAt(0).toUpperCase() + error.slice(1)}
        </small>
      )}
    </>
  );

  if (info.type === "bool")
    return (
      <div className="setting setting-check">
        <input type="checkbox" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} {...shared} />
        <div>
          <label htmlFor={id}>{copy.label}</label>
          {notes}
        </div>
      </div>
    );

  if (info.list && info.choices) {
    const chosen = Array.isArray(value) ? (value as (string | number)[]) : [];
    return (
      <fieldset className="setting setting-wide" aria-describedby={described}>
        <legend>{copy.label}</legend>
        <div className="checks">
          {info.choices.map((c) => (
            <label key={c}>
              <input
                type="checkbox"
                checked={chosen.includes(c)}
                onChange={(e) => onChange(e.target.checked ? [...chosen, c] : chosen.filter((x) => x !== c))}
              />
              {named(c)}
            </label>
          ))}
        </div>
        {notes}
      </fieldset>
    );
  }

  let control;
  if (info.choices)
    control = (
      <select
        className="field"
        value={String(value)}
        onChange={(e) => onChange(info.choices!.find((c) => String(c) === e.target.value))}
        {...shared}
      >
        {info.choices.map((c) => (
          <option key={c} value={c}>
            {named(c)}
          </option>
        ))}
      </select>
    );
  else if (info.type === "int" || info.type === "float") control = <NumberInput info={info} value={value} onChange={onChange} unit={copy.unit} shared={shared} />;
  else if (`${format}.${info.name}` === "evidence.sign_certificate") control = <FileInput value={String(value ?? "")} onChange={onChange} shared={shared} />;
  else
    control = (
      <input
        className="field"
        type={info.secret ? "password" : "text"}
        autoComplete="off"
        value={String(value ?? "")}
        onChange={(e) => onChange(e.target.value)}
        {...shared}
      />
    );
  return (
    <div className="setting">
      <label htmlFor={id}>
        {copy.label}
        {copy.unit && <span className="unit"> ({copy.unit})</span>}
      </label>
      {control}
      {notes}
    </div>
  );
}

type Shared = { id: string; "aria-describedby": string | undefined; "aria-invalid": boolean | undefined };

/** Keeps what is typed, so that "0." or an empty field on the way to a number isn't replaced under the cursor. */
function NumberInput({ info, value, onChange, shared }: { info: OptionInfo; value: unknown; onChange: (v: unknown) => void; unit?: string; shared: Shared }) {
  const shown = value === null || value === undefined ? "" : String(value);
  const [text, setText] = useState(shown);
  useEffect(() => setText((t) => (t !== "" && Number(t) === value ? t : shown)), [shown, value]);
  return (
    <input
      className="field"
      type="number"
      inputMode={info.type === "int" ? "numeric" : "decimal"}
      step={info.type === "int" ? 1 : "any"}
      min={info.min ?? undefined}
      max={info.max ?? undefined}
      placeholder={info.optional ? "No limit" : undefined}
      value={text}
      onChange={(e) => {
        setText(e.target.value);
        const n = e.target.valueAsNumber;
        if (!Number.isNaN(n)) onChange(n);
        else if (info.optional) onChange(null);
      }}
      onBlur={() => setText(shown)}
      {...shared}
    />
  );
}

function FileInput({ value, onChange, shared }: { value: string; onChange: (v: unknown) => void; shared: Shared }) {
  return (
    <div className="file-input">
      <input className="field" type="text" readOnly value={value} placeholder="None" {...shared} />
      <button
        type="button"
        className="btn btn-quiet"
        onClick={() =>
          void getClient()
            .call("export.choose_file", { kind: "certificate" }, 30 * 60_000)
            .then((r) => r.path && onChange(r.path), () => {})
        }
      >
        Choose…
      </button>
      {value && (
        <button type="button" className="btn btn-quiet" onClick={() => onChange(undefined)}>
          Remove
        </button>
      )}
    </div>
  );
}
