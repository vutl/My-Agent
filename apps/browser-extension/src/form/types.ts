/** What the content script reports about a form field. Elements stay in the page; the panel only sees refs. */

export type Kind =
  | "text" | "textarea" | "email" | "tel" | "url" | "number" | "date"
  | "select" | "radio" | "checkbox" | "checkbox-group" | "file";

/** Who owns the current value: nobody, Aya (it wrote it and the user has not changed it), or the user. */
export type Owner = "empty" | "aya" | "user";

export interface Option {
  value: string;
  label: string;
}

export interface Field {
  ref: string;
  kind: Kind;
  label: string;
  name: string;
  id: string;
  autocomplete: string;
  placeholder: string;
  required: boolean;
  disabled: boolean;
  section: string;
  options?: Option[];
  accept?: string;
  /** Class names of a file input's nearest containers ("uploadResume"): evidence when no text says what to attach. */
  context?: string;
  owner: Owner;
  /** Short preview of the current value (files: the file name). */
  value: string;
  error?: string;
  /** Profile key from the resolver, or null when the user must handle the field. */
  key: string | null;
  rule?: string;
}

export interface Frame {
  src: string;
  crossOrigin: boolean;
}

export interface Scan {
  url: string;
  title: string;
  stateVersion: number;
  fields: Field[];
  frames: Frame[];
  changes: { added: string[]; removed: string[]; errors: { ref: string; message: string }[] };
}

export interface FillAction {
  ref: string;
  value: string;
  key?: string;
}

export interface ActionResult {
  ref: string;
  key?: string;
  label: string;
  action: "fill" | "select" | "check" | "upload";
  outcome: "filled" | "skipped" | "failed";
  reason?: string;
  error?: string;
}
