import type { ChatMessage } from './types'

// Memory model (user decision): a conversation lives as long as the browser TAB.
// - thread id + messages in sessionStorage: survive a reload, vanish when the tab closes
//   (the server forgets the thread after 24 h idle).
// - anonymous user id in localStorage, only so Langfuse can group one visitor's tabs
//   (same as the sql_chatbot app).
const THREAD_KEY = 'ccc.chat.thread'
const MESSAGES_KEY = 'ccc.chat.messages'
const USER_KEY = 'ccc.chat.user'
const MAX_STORED_MESSAGES = 60
const MAX_STORED_ROWS = 200 // keeps sessionStorage well under its ~5 MB quota

export function newId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
}

function read(storage: Storage, key: string): string | null {
  try {
    return storage.getItem(key)
  } catch {
    return null // storage blocked (private mode, policy)
  }
}

function write(storage: Storage, key: string, value: string): void {
  try {
    storage.setItem(key, value)
  } catch {
    /* quota or blocked: memory still works for this page view */
  }
}

export function getThreadId(): string {
  const existing = read(sessionStorage, THREAD_KEY)
  if (existing) return existing
  const id = newId()
  write(sessionStorage, THREAD_KEY, id)
  return id
}

export function resetThread(): string {
  const id = newId()
  write(sessionStorage, THREAD_KEY, id)
  write(sessionStorage, MESSAGES_KEY, '[]')
  return id
}

export function getUserId(): string {
  const existing = read(localStorage, USER_KEY)
  if (existing) return existing
  const id = newId()
  write(localStorage, USER_KEY, id)
  return id
}

export function loadMessages(): ChatMessage[] {
  const raw = read(sessionStorage, MESSAGES_KEY)
  if (!raw) return []
  try {
    const parsed = JSON.parse(raw) as ChatMessage[]
    // A reload mid-answer leaves a pending message behind: show it as interrupted.
    return parsed.map((m) => (m.pending ? { ...m, pending: false, stopped: true } : m))
  } catch {
    return []
  }
}

export function saveMessages(messages: ChatMessage[]): void {
  const slim = messages.slice(-MAX_STORED_MESSAGES).map((m) => {
    if (!m.table && !m.chart) return m
    const rows = m.table?.rows.slice(0, MAX_STORED_ROWS)
    const chart = m.chart && {
      ...m.chart,
      data: { values: rows ?? [] },
    }
    return { ...m, table: m.table && { ...m.table, rows: rows ?? [] }, chart }
  })
  write(sessionStorage, MESSAGES_KEY, JSON.stringify(slim))
}
