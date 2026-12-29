import { useEffect, useRef } from 'react'
import Message from './Message'

const examples = [
  ['</>', 'Write code', 'Write a Python script to find duplicate files by content.'],
  ['?', 'Explain a concept', 'Explain Docker volumes with a practical example.'],
  ['#', 'Design a schema', 'Design a PostgreSQL schema for a simple issue tracker.'],
]

function Robot() {
  return (
    <svg className="robot" viewBox="0 0 56 31" shapeRendering="crispEdges" aria-hidden="true">
      <ellipse cx="28" cy="29" rx="10" ry="1" fill="#eae7ff" />
      <path fill="#a89bff" d="M7 12h1v2h2v1H8v2H7v-2H5v-1h2zM44 4h2v2h2v2h-2v2h-2V8h-2V6h2zM48 20h1v1h1v1h-1v1h-1v-1h-1v-1h1zM13 5h2v2h-2z" />
      <path fill="#302560" d="M26 1h4v4h-1v2h8v2h2v4h2v6h-2v2h-2v2h-3v3h-4v-3h-4v3h-4v-3h-3v-2h-2v-2h-2v-6h2V9h2V7h8V5h-1z" />
      <path fill="#8065ff" d="M19 9h18v12H19zM16 14h2v4h-2zM38 14h2v4h-2z" />
      <path fill="#cec7ff" d="M19 9h18v2H21v8h-2zM27 2h2v2h-2z" />
      <path fill="#211948" d="M22 12h12v1h1v5h-1v1H22v-1h-1v-5h1z" />
      <path fill="#adfbff" d="M24 14h2v3h-2zM30 14h2v3h-2z" />
    </svg>
  )
}

export default function ChatWindow({ messages, pending, busy, suggest, edit, remove }) {
  const list = useRef(null)
  useEffect(() => {
    list.current.scrollTop = list.current.scrollHeight
  }, [messages.length, pending])

  return (
    <section className="conversation" ref={list} aria-label="Conversation">
      {!messages.length && !pending ? (
        <div className="welcome">
          <Robot />
          <h1>What are we building?</h1>
          <p>Ask a coding question or try a prompt below.</p>
          <div className="examples">
            {examples.map(([symbol, label, text]) => (
              <button key={label} disabled={busy} onClick={() => suggest(text)}>
                <b>{symbol}</b>
                <strong>{label}</strong>
                {text}
              </button>
            ))}
          </div>
        </div>
      ) : (
        <div className="thread">
          {messages.map(message => (
            <Message key={message.id} message={message} busy={busy} edit={edit} remove={remove} />
          ))}
          {pending && <><article className="user"><strong>You</strong><p>{pending}</p></article>
            <div role="status">Generating a reply…</div></>}
        </div>
      )}
    </section>
  )
}
