/**
 * Session ID and bring-your-own Groq key helpers (Task 26).
 * Persisted in localStorage only, with an in-memory fallback when storage is unavailable.
 */

const SESSION_KEY = "verbatim.session_id";
const BYO_KEY = "verbatim.byo_groq_key";

let memorySessionId: string | null = null;
let memoryByoKey: string | null = null;

function uuid4(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (ch) => {
    const r = (Math.random() * 16) | 0;
    const v = ch === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

export function getSessionId(): string {
  try {
    const existing = window.localStorage.getItem(SESSION_KEY);
    if (existing) {
      return existing;
    }
    const created = uuid4();
    window.localStorage.setItem(SESSION_KEY, created);
    return created;
  } catch {
    if (!memorySessionId) {
      memorySessionId = uuid4();
    }
    return memorySessionId;
  }
}

export function getByoKey(): string | null {
  try {
    return window.localStorage.getItem(BYO_KEY) || memoryByoKey;
  } catch {
    return memoryByoKey;
  }
}

export function setByoKey(key: string | null): void {
  const clean = (key ?? "").trim() || null;
  memoryByoKey = clean;
  try {
    if (clean) {
      window.localStorage.setItem(BYO_KEY, clean);
    } else {
      window.localStorage.removeItem(BYO_KEY);
    }
  } catch {
    // fallback is memoryByoKey
  }
}
