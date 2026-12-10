import {
  useId,
  useState,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { cx } from "../cx";

interface FieldShellProps {
  label: string;
  /** "Required" / "Optional" next to the label. */
  note?: string;
  hint?: ReactNode;
  /** The error says how to fix it; it replaces the hint. */
  error?: string;
  children: (props: { id: string; "aria-invalid"?: boolean; "aria-describedby"?: string; className: string }) => ReactNode;
}

/** Boxed form field for dialogs and dense forms: label, control, hint or error. */
export function FormField({ label, note, hint, error, children }: FieldShellProps) {
  const id = useId();
  const helpId = `${id}-help`;
  const help = error ?? hint;
  return (
    <div className="qx-fl">
      <label htmlFor={id}>
        {label}
        {note && <small>{note}</small>}
      </label>
      {children({
        id,
        "aria-invalid": error ? true : undefined,
        "aria-describedby": help ? helpId : undefined,
        className: cx("qx-in", error && "qx-in--err"),
      })}
      {help && (
        <span id={helpId} className={cx("qx-hint", error && "qx-hint--err")}>
          {help}
        </span>
      )}
    </div>
  );
}

type Shared = { label: string; note?: string; hint?: ReactNode; error?: string; mono?: boolean };

export function TextInput({ label, note, hint, error, mono, className, style, ...rest }: Shared & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <FormField label={label} note={note} hint={hint} error={error}>
      {(p) => (
        <input
          type="text"
          {...rest}
          {...p}
          className={cx(p.className, className)}
          style={mono ? { fontFamily: "var(--font-mono)", fontSize: 13, ...style } : style}
        />
      )}
    </FormField>
  );
}

export function TextArea({ label, note, hint, error, className, ...rest }: Shared & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <FormField label={label} note={note} hint={hint} error={error}>
      {(p) => <textarea {...rest} {...p} className={cx(p.className, className)} />}
    </FormField>
  );
}

export function Select({
  label, note, hint, error, options, className, ...rest
}: Shared & SelectHTMLAttributes<HTMLSelectElement> & { options: Array<{ value: string; label: string }> }) {
  return (
    <FormField label={label} note={note} hint={hint} error={error}>
      {(p) => (
        <select {...rest} {...p} className={cx(p.className, className)}>
          {options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      )}
    </FormField>
  );
}

/** A checkbox or radio row with its label. */
export function Checkbox({ children, type = "checkbox", ...rest }: InputHTMLAttributes<HTMLInputElement> & { children: ReactNode }) {
  return (
    <label className="qx-check">
      <input type={type} {...rest} />
      <span>{children}</span>
    </label>
  );
}

interface DropZoneProps {
  /** Comma list for the file picker: ".pdf,.xlsx,.txt,.eml". */
  accept: string;
  /** "TXT, EML, PDF, Excel or JSON". */
  formats: string;
  file: File | null;
  onFile: (file: File | null) => void;
  label?: string;
}

const fileKind = (name: string) => {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  return ext === "xlsx" ? "Excel" : ext.toUpperCase();
};

/** "184 KB", "1.2 MB". */
export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** One file: dropped or chosen. Shows the chosen file's name, type and size, and Remove. */
export function DropZone({ accept, formats, file, onFile, label = "Drop one file here, or choose a file" }: DropZoneProps) {
  const [over, setOver] = useState(false);
  const id = useId();
  return (
    <label
      htmlFor={id}
      className={cx("qx-drop", (over || file) && "qx-drop--over")}
      style={{ position: "relative" }}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        onFile(e.dataTransfer.files[0] ?? null);
      }}
    >
      <input id={id} type="file" accept={accept} onChange={(e) => { onFile(e.target.files?.[0] ?? null); e.target.value = ""; }} />
      {file ? (
        <>
          <b style={{ fontWeight: 500, color: "var(--ink)" }}>{file.name}</b>
          <span className="qx-meta">
            {fileKind(file.name)} · {fileSize(file.size)} ·{" "}
            <button
              type="button"
              className="qx-linkish"
              onClick={(e) => {
                e.preventDefault();
                onFile(null);
              }}
            >
              Remove
            </button>{" "}
            · drop another file to replace it
          </span>
        </>
      ) : (
        <>
          <span style={{ fontWeight: 500, color: "var(--ink)" }}>{label}</span>
          <span className="qx-meta">{formats}</span>
        </>
      )}
    </label>
  );
}

/** A single, prominent value on one rule (Instrument Field): label above, value on an underline. */
export function UnderlineField({
  label, hint, error, numeric, mono, ...rest
}: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string; error?: string; numeric?: boolean; mono?: boolean }) {
  const id = useId();
  return (
    <div className={cx("q-field", error && "q-field--error")}>
      <label className="q-lab" htmlFor={id}>{label}</label>
      <input id={id} className={cx("q-input", numeric && "q-input--num", mono && "q-input--mono")} aria-invalid={error ? true : undefined} {...rest} />
      {(error ?? hint) && <span className="q-field__hint">{error ?? hint}</span>}
    </div>
  );
}
