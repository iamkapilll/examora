/** Format/parse datetime-local values in the browser's timezone. */
export function toLocalDateTimeInput(value: Date | string): string {
  const date = value instanceof Date ? value : new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
    .toISOString()
    .slice(0, 16);
}

export function localDateTimeToIso(value: string): string {
  return new Date(value).toISOString();
}
