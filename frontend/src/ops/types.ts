export type Status = "needs_person" | "with_person" | "waiting" | "fixed" | "returned" | "opted_out" | "closed";
export type Summary = {
  id: string; name: string; awb: string; brand: string; reason: string; language: string; status: Status;
  practice: boolean; taken_by: string | null; opted_out: boolean; urgent: boolean; waiting_since: string | null;
  staff_reasons: { reason: string; since: string }[];
  last: { sender: Sender; text: string; at: string } | null;
};
export type Sender = "agent" | "customer" | "staff";
export type List = {
  chats: Summary[]; counts: Partial<Record<Status, number>>;
  options: { brand: string[]; reason: string[]; language: string[] };
};
export type Details = Summary & {
  can_message: boolean; can_fix: boolean; saving: boolean;
  parcel: {
    state: string; phone: string; items: string[]; amount: number; payment: string; remark: string | null;
    attempt: number; failed_at: string; address: Record<string, string> | null;
  };
  messages: { id: number; sender: Sender; text: string; at: string; understood: Record<string, unknown>;
    read_as: string[]; ai_saw: string | null; wrong: Wrong | null }[];
  summary: {
    wants: { what: string; text: string } | null; agreed: string | null; discussed: string | null;
    tms: string; missing: string | null; next: string[];
  };
  history: { at: string; what: string; detail: string | null }[];
  open_slots: Record<string, string[]>;
};
export type Wrong = { by: string; note: string; at: string };
export type WrongReply = Wrong & {
  id: number; chat: string; name: string; customer: string | null; reply: string; test: unknown };
export type Period = "today" | "week" | "all";
export const PERIOD: Record<Period, string> = { today: "Today", week: "Last 7 days", all: "All time" };
export type Numbers = {
  contacted: number; resolved: number; rescued: number; rescued_without_day: number;
  minutes_to_resolve: number | null; ai_cost: number; cost_per_rescue: number | null;
  unpriced_models: string[]; by_reason: { reason: string; contacted: number; rescued: number }[];
};

export const STATUS: Record<Status, string> = {
  needs_person: "Needs a person", with_person: "With a person", waiting: "Waiting for customer",
  fixed: "Fixed", returned: "Returned", opted_out: "Opted out", closed: "Closed",
};
const LANGUAGE: Record<string, string> = {
  en: "English", hi: "Hindi", hinglish: "Hinglish", ta: "Tamil", tanglish: "Tamil in English letters",
};
export const language = (code: string) => LANGUAGE[code] ?? code;

/** COD_NOT_READY becomes "COD not ready" */
export const plain = (code: string) => {
  const words = code.toLowerCase().replaceAll("_", " ").replace(/\b(cod|rto|otp)\b/g, (w) => w.toUpperCase());
  return words[0].toUpperCase() + words.slice(1);
};
/** The same inside a sentence: "address issue", but still "COD not ready" */
export const inSentence = (code: string) => plain(code).replace(/^[A-Z](?=[a-z])/, (l) => l.toLowerCase());
const show = (options: Intl.DateTimeFormatOptions) => (at: string) =>
  new Date(at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", ...options });
export const moment = show({ day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
export const dayName = show({ weekday: "long", day: "numeric", month: "short" });

export const time = show({ hour: "numeric", minute: "2-digit" });

/** Details in the history can be codes: "en" becomes "English", "ADDRESS_ISSUE" becomes "Address issue" */
export const readable = (detail: string) =>
  LANGUAGE[detail] ?? (/^[A-Z]+(_[A-Z]+)+$/.test(detail) ? plain(detail) : detail);

export const LIMIT = 10;  // rupees per rescue, from the brief
export const rupees = (amount: number) => `₹${amount.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
export const percent = (part: number, whole: number) => (whole ? `${Math.round((part / whole) * 100)}%` : "0%");
export const cost = (n: Numbers) => (n.cost_per_rescue === null ? "–" : rupees(n.cost_per_rescue));
export const length = (minutes: number | null) => (minutes === null ? "–" : minutes < 1 ? "under 1 min"
  : minutes < 90 ? `${Math.round(minutes)} min` : `${(minutes / 60).toFixed(1)} hr`);

export const waited = (since: string) => {
  const minutes = Math.max(0, Math.floor((Date.now() - Date.parse(since)) / 60000));
  if (minutes < 60) return `${minutes} min`;
  return minutes < 1440 ? `${Math.floor(minutes / 60)} hr` : `${Math.floor(minutes / 1440)} d`;
};
