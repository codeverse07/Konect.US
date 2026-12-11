/**
 * Safely parse backend ISO timestamps as UTC even if the string omits 'Z' or '+00:00'.
 */
export function parseUtcDate(value?: string | null): Date | null {
  if (!value) return null;
  const trimmed = value.trim();
  const hasTz = /([zZ]|[+-]\d{2}:?\d{2})$/.test(trimmed);
  const iso = hasTz ? trimmed : `${trimmed}Z`;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? new Date(trimmed) : d;
}

export function formatChatTime(value?: string | null): string {
  const d = parseUtcDate(value);
  if (!d) return "";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}
