import { useCallback, useEffect, useRef, useState } from 'react'
import { ChicagoStar } from '../components/ChicagoStar'
import { AssistantMessage } from '../components/chat/AssistantMessage'
import { ChartPanel } from '../components/chat/ChartPanel'
import { getThreadId, getUserId, loadMessages, newId, resetThread, saveMessages } from '../chat/storage'
import { ChatHttpError, streamChat } from '../chat/stream'
import type { ChartSpec, ChatMessage, DoneEvent, QueryInfo, Step, TableData } from '../chat/types'

// The /chat page: a streamed conversation with the crime-data assistant (rag/ service).
// Memory is per browser tab (see chat/storage.ts); the server keeps the context, this page
// keeps the transcript so a reload doesn't blank it.

const MAX_CHARS = 1000
const EXAMPLES = [
  'How many thefts were there in Wicker Park in 2024?',
  'Show the monthly trend of homicides in 2023',
  'Which 5 community areas had the most robberies last year?',
  'How did burglaries in 2015 compare with 2025?',
  "What's the crime forecast for Lincoln Park next week?",
  'Why does midnight look like the busiest hour?',
]

export function ChatPage() {
  const [messages, setMessages] = useState<ChatMessage[]>(() => loadMessages())
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [panel, setPanel] = useState<ChatMessage | null>(null)
  const threadRef = useRef<string>(getThreadId())
  const abortRef = useRef<AbortController | null>(null)
  const listEndRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  // Persist the transcript between answers (not on every streamed token).
  useEffect(() => {
    if (!busy) saveMessages(messages)
  }, [messages, busy])

  // Follow the conversation as it grows.
  useEffect(() => {
    listEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages])

  const patch = useCallback((id: string, update: (m: ChatMessage) => ChatMessage) => {
    setMessages((prev) => prev.map((m) => (m.id === id ? update(m) : m)))
  }, [])

  const send = useCallback(
    async (text: string) => {
      const question = text.trim().slice(0, MAX_CHARS)
      if (!question || busy) return
      const botId = newId()
      setMessages((prev) => [
        ...prev,
        { id: newId(), role: 'user', content: question },
        { id: botId, role: 'assistant', content: '', pending: true, step: 'planning' },
      ])
      setInput('')
      setBusy(true)
      const controller = new AbortController()
      abortRef.current = controller

      try {
        await streamChat(
          { message: question, thread_id: threadRef.current, user_id: getUserId() },
          (event, data) => {
            switch (event) {
              case 'status':
                patch(botId, (m) => ({ ...m, step: (data as { step: Step }).step }))
                break
              case 'token':
                patch(botId, (m) => ({ ...m, content: m.content + (data as string) }))
                break
              case 'table':
                patch(botId, (m) => ({ ...m, table: data as TableData }))
                break
              case 'chart':
                patch(botId, (m) => ({ ...m, chart: data as ChartSpec }))
                break
              case 'query':
                patch(botId, (m) => ({ ...m, query: data as QueryInfo }))
                break
              case 'suggestions':
                patch(botId, (m) => ({ ...m, suggestions: data as string[] }))
                break
              case 'error':
                patch(botId, (m) => ({ ...m, error: (data as { message: string }).message }))
                break
              case 'done': {
                const d = data as DoneEvent
                patch(botId, (m) => ({
                  ...m,
                  pending: false,
                  traceId: d.trace_id,
                  outcome: d.outcome,
                  dataThrough: d.data_through,
                }))
                break
              }
            }
          },
          controller.signal,
        )
      } catch (e) {
        const err = e as Error
        patch(botId, (m) =>
          err.name === 'AbortError'
            ? { ...m, stopped: true }
            : {
                ...m,
                error:
                  err instanceof ChatHttpError
                    ? `The assistant couldn't take that question (${err.message}).`
                    : 'The assistant is unreachable right now. Please try again in a moment.',
              },
        )
      } finally {
        patch(botId, (m) => ({ ...m, pending: false }))
        abortRef.current = null
        setBusy(false)
        inputRef.current?.focus()
      }
    },
    [busy, patch],
  )

  const newChat = () => {
    abortRef.current?.abort()
    threadRef.current = resetThread()
    setMessages([])
    setPanel(null)
    inputRef.current?.focus()
  }

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      void send(input)
    }
  }

  const empty = messages.length === 0

  return (
    <main className={`page chat-page${panel ? ' with-panel' : ''}`}>
      <div className="chat-main">
        {empty ? (
          <section className="hero chat-hero">
            <h1>
              <ChicagoStar className="hero-star" />
              <span className="hero-white">Ask</span>
              <span className="hero-red">Crime</span>
              <span className="hero-white">Data</span>
            </h1>
            <p>
              Ask about reported crime in Chicago from <strong>2001</strong> to the latest data, by
              neighbourhood, ward or police district, or about the <strong>forecasts</strong>. Answers come
              from the city's crime records, with the query and data shown.
            </p>
            <div className="suggestions examples">
              {EXAMPLES.map((q) => (
                <button key={q} type="button" className="chip chip-quiet" onClick={() => void send(q)}>
                  {q}
                </button>
              ))}
            </div>
          </section>
        ) : (
          <div className="chat-toolbar">
            <button type="button" className="link-btn" onClick={newChat}>
              + New chat
            </button>
          </div>
        )}

        <div className="chat-log" aria-live="polite">
          {messages.map((m, i) =>
            m.role === 'user' ? (
              <div key={m.id} className="msg msg-user">
                <p>{m.content}</p>
              </div>
            ) : (
              <AssistantMessage
                key={m.id}
                message={m}
                isLast={i === messages.length - 1}
                onSuggest={(q) => void send(q)}
                onExpand={setPanel}
                onFeedback={(id, value) => patch(id, (x) => ({ ...x, feedback: value }))}
              />
            ),
          )}
          <div ref={listEndRef} />
        </div>

        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault()
            void send(input)
          }}
        >
          <textarea
            ref={inputRef}
            value={input}
            onChange={(e) => setInput(e.target.value.slice(0, MAX_CHARS))}
            onKeyDown={onKeyDown}
            placeholder="Ask about crime in Chicago…"
            rows={1}
            maxLength={MAX_CHARS}
            aria-label="Your question"
            autoFocus
          />
          {busy ? (
            <button type="button" className="send-btn" onClick={() => abortRef.current?.abort()}>
              Stop
            </button>
          ) : (
            <button type="submit" className="send-btn" disabled={!input.trim()}>
              Ask
            </button>
          )}
        </form>
        <p className="chat-privacy">
          {input.length > MAX_CHARS * 0.8 && (
            <span>
              {input.length}/{MAX_CHARS} ·{' '}
            </span>
          )}
          Answers are generated by an AI model (Groq) from public crime records and can be wrong; check the data
          shown. Questions are logged anonymously to improve the assistant: don't include personal information.
        </p>
      </div>

      {panel && <ChartPanel key={panel.id} message={panel} onClose={() => setPanel(null)} />}
    </main>
  )
}
