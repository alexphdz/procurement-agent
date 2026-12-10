import type { ReactNode } from "react";

export interface MailFile {
  name: string;
  href: string;
}

const EXTENSION_TAG: Record<string, string> = { xlsx: "XLS", xls: "XLS", docx: "DOC", doc: "DOC", pdf: "PDF", csv: "CSV", txt: "TXT", eml: "EML", json: "JSON" };

/** A download chip for a file (drafts, comparison files, attachments). */
export function FileChip({ name, href, compact }: MailFile & { compact?: boolean }) {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  return (
    <a className="qx-file" href={href} download style={compact ? { height: 36 } : undefined}>
      <i>{EXTENSION_TAG[ext] ?? ext.toUpperCase().slice(0, 4)}</i>
      {name}
    </a>
  );
}

interface MailPreviewProps {
  title: string;
  to: ReactNode;
  subject: string;
  /** The exact message. Shown as plain text, never as formatting or links. */
  body: string;
  files?: MailFile[];
  /** Fills its container's height and scrolls inside. */
  fill?: boolean;
}

/** The exact content that goes out, next to the action that sends it. */
export function MailPreview({ title, to, subject, body, files, fill }: MailPreviewProps) {
  return (
    <section className="qx-mail" style={fill ? { flex: 1, minHeight: 0 } : undefined} aria-label={title}>
      <div className="qx-row qx-between" style={{ padding: "16px 20px 0" }}>
        <h2 className="qx-h3">{title}</h2>
        <span className="qx-meta">plain text · exact</span>
      </div>
      <div className="qx-mail__head" style={{ borderBottom: 0, paddingBottom: 8, alignItems: "center" }}>
        <span>To</span>
        <span>{to}</span>
        <span>Subject</span>
        <span>{subject}</span>
      </div>
      <pre style={{ borderTop: "1px solid var(--border)" }}>{body}</pre>
      {files && files.length > 0 && (
        <div className="qx-row" style={{ padding: "12px 20px 14px", borderTop: "1px solid var(--border)", gap: 8, flexWrap: "wrap" }}>
          {files.map((file) => (
            <FileChip key={file.name} {...file} compact />
          ))}
        </div>
      )}
    </section>
  );
}

/** Untrusted text (emails, quotes, entered text) as plain text inside a quiet well. */
export function PlainText({ children, well }: { children: string; well?: boolean }) {
  const text = <pre className="qx-plain">{children}</pre>;
  return well ? <div className="qx-quote">{text}</div> : text;
}
