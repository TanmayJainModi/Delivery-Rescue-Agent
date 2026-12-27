/** The visitor's own chats, kept in their browser. There is no public list. */
type Recent = { id: string; name: string; what: string; at: string };
const KEY = "practice_chats";

export function mine(): Recent[] {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(saved) ? saved : [];
  } catch {
    return [];
  }
}

export function remember(chat: Recent) {
  try {
    localStorage.setItem(KEY, JSON.stringify([chat, ...mine()].slice(0, 8)));
  } catch { /* private browsing: the chat still works */ }
}
