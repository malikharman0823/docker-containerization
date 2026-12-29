import { useState } from 'react'

export default function Message({ message, busy, edit, remove }) {
  const { id, content, role, created_at } = message
  const [draft, setDraft] = useState(null)
  const time = new Date(created_at)
  return (
    <article className={role}>
      <div className="byline">
        <strong>{role === 'user' ? 'You' : role === 'assistant' ? 'Assistant' : 'System'}</strong>
        <time dateTime={created_at} title={time.toLocaleString()}>
          {time.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
        </time>
        {draft === null && <>
          <button disabled={busy} onClick={() => setDraft(content)}>Edit</button>
          <button disabled={busy} onClick={() => {
            if (window.confirm('Delete this message?')) remove(id)
          }}>Delete</button>
        </>}
      </div>
      {draft === null ? <p>{content}</p> : (
        <form onSubmit={async event => {
          event.preventDefault()
          if (await edit(id, draft.trim())) setDraft(null)
        }}>
          <textarea aria-label="Edit message" rows={4} value={draft} onChange={event => setDraft(event.target.value)} />
          <button disabled={busy || !draft.trim()}>Save</button>
          <button type="button" disabled={busy} onClick={() => setDraft(null)}>Cancel</button>
        </form>
      )}
    </article>
  )
}
