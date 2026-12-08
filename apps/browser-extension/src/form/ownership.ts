/** Authority belongs to a DOM control and its last verified value, never to its entry. */
const writes = new WeakMap<Element, string>();
export type Snapshot = string | string[];
export const encode = (value: Snapshot): string => JSON.stringify(value);
export const empty = (value: Snapshot): boolean => Array.isArray(value) ? value.every((part) => !part) : !value;
export function owned(element: Element, value: Snapshot): boolean {
  return element.isConnected && writes.get(element) === encode(value);
}
export function writable(element: Element, value: Snapshot): boolean {
  return element.isConnected && (empty(value) || owned(element, value));
}
export function remember(element: Element, value: Snapshot): void {
  if (element.isConnected) writes.set(element, encode(value));
}

// A range picker is one DOM control, but a partial write must not claim its untouched endpoint.
const dateWrites = new WeakMap<Element, Map<number, string>>();
export function writableDate(element: Element, index: number, value: string): boolean {
  return element.isConnected && (!value || dateWrites.get(element)?.get(index) === value);
}
export function rememberDate(element: Element, index: number, value: string): void {
  if (!element.isConnected) return;
  const parts = dateWrites.get(element) || new Map<number, string>();
  parts.set(index, value);
  dateWrites.set(element, parts);
}
