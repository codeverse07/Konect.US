const TOKEN_KEY = "konect_access_token";
const API_BASE = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

export function getStoredToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  localStorage.removeItem(TOKEN_KEY);
  if (token) sessionStorage.setItem(TOKEN_KEY, token);
  else sessionStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const FIELD_LABELS: Record<string, string> = {
  email: "Email address",
  email_or_username: "Email or username",
  username: "Username",
  display_name: "Display name",
  name: "Name",
  password: "Password",
  new_password: "New password",
  token: "Verification token",
  confirmation_text: "Confirmation text",
  title: "Title",
  topic: "Topic",
  mode: "Mode",
  invitee_identifier: "Invitee email or username",
  invitation_message: "Invitation note",
  raw_narrative: "Perspective",
  feelings_stated: "Feelings",
  core_needs: "Core needs",
  approved_summary: "Summary",
  text: "Text",
  description: "Description",
  category: "Category",
  severity: "Severity",
  content: "Message",
  emoji: "Reaction",
  mood_label: "Mood",
  mood_tag: "Mood",
  intensity: "Intensity",
  energy_level: "Energy level",
  note: "Note",
  prompt_used: "Prompt",
  bio: "Bio",
  avatar_url: "Avatar URL",
  avatar_color: "Avatar color",
  cultural_background: "Cultural background",
  communication_style: "Communication style",
  preferred_language: "Preferred language",
  pronouns: "Pronouns",
  timezone: "Timezone",
  theme: "Theme",
  ai_intervention_style: "AI pacing style",
  data_retention_days: "Data retention days",
  scope: "Consent setting",
  answers: "Assessment answer",
  dimension_key: "Preference dimension",
  new_score: "Score",
  reason: "Reason",
  depth: "Explanation depth",
  tone: "Preferred tone",
  structure: "Structure",
  reasoning: "Reasoning style",
  corrected_emotion: "Feedback label",
  correction_note: "Feedback note",
  outcome_summary: "Outcome summary",
  resolution_notes: "Resolution notes",
};

const ENUM_FIELDS = new Set([
  "mode",
  "action",
  "status",
  "category",
  "severity",
  "theme",
  "ai_intervention_style",
  "scope",
  "depth",
  "tone",
  "structure",
  "reasoning",
]);

function fallbackForStatus(status: number): string {
  if (status === 400 || status === 422) return "Please check your input and try again.";
  if (status === 401) return "Please sign in and try again.";
  if (status === 403) return "You do not have permission to perform this action.";
  if (status === 404) return "The requested item could not be found.";
  if (status === 409) return "This conflicts with existing information. Please check and try again.";
  if (status === 429) return "Too many attempts. Please wait a moment and try again.";
  if (status === 502 || status === 503 || status === 504) {
    return "The service is temporarily unavailable. Please try again in a moment.";
  }
  if (status >= 500) return "Something went wrong on our side. Please try again.";
  return "Could not complete your request. Please try again.";
}

function humanizeFieldName(field: string): string {
  if (!field) return "Input";
  if (FIELD_LABELS[field]) return FIELD_LABELS[field];
  const spaced = field.replace(/_/g, " ").trim();
  return spaced ? spaced.charAt(0).toUpperCase() + spaced.slice(1) : "Input";
}

function extractFieldKey(loc: unknown): string {
  if (!Array.isArray(loc)) return "";
  const parts = loc.filter(
    (p) => p !== "body" && p !== "query" && p !== "path" && p !== "header"
  );
  if (parts.length === 0) return "";
  if (parts.length >= 2 && String(parts[0]) === "answers") return "answers";
  return String(parts[parts.length - 1]);
}

function formatValidationItem(err: any): string {
  const errType = String(err?.type || "");
  const ctx = err?.ctx && typeof err.ctx === "object" ? err.ctx : {};
  const rawMsg = String(err?.msg || "");
  const field = extractFieldKey(err?.loc);
  const label = humanizeFieldName(field);

  if (errType === "json_invalid" || errType === "json_type") {
    return "Invalid request data. Please refresh and try again.";
  }
  if (field === "confirmation_text" && errType === "string_pattern_mismatch") {
    return "Please type DELETE in all caps to confirm account deletion.";
  }
  if (field === "username" && errType === "string_pattern_mismatch") {
    return "Username can only contain letters, numbers, dots (.), hyphens (-), and underscores (_).";
  }
  if (
    (field === "email" || rawMsg.toLowerCase().includes("email")) &&
    (errType === "value_error" || errType === "string_pattern_mismatch")
  ) {
    return "Please enter a valid email address.";
  }
  if (errType === "string_too_short") {
    const minLen = ctx.min_length;
    if (field === "token" && minLen != null) {
      return `Please enter a valid token (at least ${minLen} characters).`;
    }
    if (field === "raw_narrative" && minLen != null) {
      return `Please share a bit more about your perspective (at least ${minLen} characters).`;
    }
    if (field === "approved_summary" && minLen != null) {
      return `Please write at least ${minLen} characters for the summary you want to share.`;
    }
    if (field === "description" && minLen != null) {
      return `Please provide a brief description (at least ${minLen} characters).`;
    }
    if (field === "text" && minLen != null) {
      return `Please enter at least ${minLen} characters.`;
    }
    if (field === "content") return "Message cannot be empty.";
    if (field === "display_name") return "Display name cannot be empty.";
    if (minLen === 1) return `${label} is required.`;
    if (minLen != null) return `${label} must be at least ${minLen} characters.`;
    return `${label} is too short.`;
  }
  if (errType === "string_too_long") {
    const maxLen = ctx.max_length;
    if (maxLen != null) return `${label} must be at most ${maxLen} characters.`;
    return `${label} is too long.`;
  }
  if (errType === "string_pattern_mismatch") {
    if (ENUM_FIELDS.has(field)) return `Please select a valid ${label.toLowerCase()}.`;
    return `${label} format is invalid.`;
  }
  if (errType === "missing") return `${label} is required.`;
  if (errType === "greater_than_equal" && ctx.ge != null) return `${label} must be at least ${ctx.ge}.`;
  if (errType === "greater_than" && ctx.gt != null) return `${label} must be greater than ${ctx.gt}.`;
  if (errType === "less_than_equal" && ctx.le != null) return `${label} must be at most ${ctx.le}.`;
  if (errType === "less_than" && ctx.lt != null) return `${label} must be less than ${ctx.lt}.`;
  if (
    errType === "int_parsing" ||
    errType === "int_type" ||
    errType === "float_parsing" ||
    errType === "float_type"
  ) {
    return `${label} must be a valid number.`;
  }
  if (errType === "bool_parsing" || errType === "bool_type") {
    return `${label} must be yes or no.`;
  }
  if (errType === "literal_error" || errType === "enum") {
    return `Please select a valid ${label.toLowerCase()}.`;
  }
  if (errType === "too_short") return `Please provide more details for ${label.toLowerCase()}.`;
  if (errType === "too_long") return `${label} has too many items.`;
  if (errType === "value_error") {
    const cleaned = rawMsg.replace(/^Value error,\s*/i, "").trim();
    if (cleaned && !/[{}\[\]]/.test(cleaned)) {
      const withPeriod = cleaned.endsWith(".") ? cleaned : `${cleaned}.`;
      return withPeriod.charAt(0).toUpperCase() + withPeriod.slice(1);
    }
  }
  return `Please check your ${label.toLowerCase()} and try again.`;
}

function looksTechnical(msg: string): boolean {
  const lower = msg.toLowerCase();
  return (
    lower.includes("<!doctype") ||
    lower.includes("<html") ||
    lower.includes("traceback (most recent call last)") ||
    lower.includes("sqlalchemy.exc") ||
    lower.includes("operationalerror") ||
    lower.includes("integrityerror") ||
    lower.includes("pydantic") ||
    /\b(typeerror|valueerror|keyerror|attributeerror|internal server error)\b/i.test(msg)
  );
}

function formatErrorDetail(detail: unknown, status: number): string {
  if (Array.isArray(detail)) {
    const messages: string[] = [];
    for (const item of detail) {
      const formatted =
        typeof item === "string"
          ? formatErrorDetail(item, status)
          : item && typeof item === "object" && ("loc" in item || "type" in item || "msg" in item)
          ? formatValidationItem(item)
          : "";
      if (formatted && !messages.includes(formatted)) {
        messages.push(formatted);
      }
      if (messages.length >= 3) break;
    }
    return messages.length > 0 ? messages.join(" ") : fallbackForStatus(status);
  }

  if (typeof detail === "string") {
    const trimmed = detail.trim();
    if (!trimmed) return fallbackForStatus(status);
    // Defense in depth: if a backend or proxy ever returned a JSON-stringified validation array/object
    if ((trimmed.startsWith("[") && trimmed.endsWith("]")) || (trimmed.startsWith("{") && trimmed.endsWith("}"))) {
      try {
        const parsed = JSON.parse(trimmed);
        return formatErrorDetail(parsed, status);
      } catch {
        return fallbackForStatus(status);
      }
    }
    if (looksTechnical(trimmed)) {
      return fallbackForStatus(status);
    }
    return trimmed;
  }

  if (detail && typeof detail === "object") {
    const obj = detail as Record<string, unknown>;
    if ("detail" in obj && obj.detail !== detail) return formatErrorDetail(obj.detail, status);
    if ("message" in obj && obj.message !== detail) return formatErrorDetail(obj.message, status);
    if ("msg" in obj && typeof obj.msg === "string") {
      return "loc" in obj || "type" in obj ? formatValidationItem(obj) : formatErrorDetail(obj.msg, status);
    }
    if ("error" in obj && typeof obj.error === "string") return formatErrorDetail(obj.error, status);
  }

  return fallbackForStatus(status);
}

export async function apiRequest<T = any>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const url = path.startsWith("http") ? path : `${API_BASE}${path}`;
  let res: Response;
  try {
    res = await fetch(url, { ...options, headers });
  } catch {
    throw new ApiError(0, "Unable to connect to the server. Please check your connection and try again.");
  }
  const text = await res.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const rawDetail =
      data && typeof data === "object"
        ? data.detail ?? data.message ?? data.error
        : data;
    throw new ApiError(res.status, formatErrorDetail(rawDetail, res.status));
  }
  return data as T;
}

export const api = {
  get: <T = any>(path: string) => apiRequest<T>(path),
  post: <T = any>(path: string, body?: any) =>
    apiRequest<T>(path, { method: "POST", body: body !== undefined ? JSON.stringify(body) : undefined }),
  put: <T = any>(path: string, body?: any) =>
    apiRequest<T>(path, { method: "PUT", body: body !== undefined ? JSON.stringify(body) : undefined }),
  patch: <T = any>(path: string, body?: any) =>
    apiRequest<T>(path, { method: "PATCH", body: body !== undefined ? JSON.stringify(body) : undefined }),
  delete: <T = any>(path: string) => apiRequest<T>(path, { method: "DELETE" }),
};
