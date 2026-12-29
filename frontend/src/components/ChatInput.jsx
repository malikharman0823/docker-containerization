export default function ChatInput({ draft, setDraft, send, busy }) {
  function submit(event) {
    event.preventDefault()
    if (draft.trim() && !busy) send(draft.trim())
  }

  return (
    <form className="composer" onSubmit={submit}>
      <textarea aria-label="Message" placeholder="Ask a question or paste some code…"
        rows={2} value={draft} readOnly={busy}
        onChange={event => setDraft(event.target.value)}
        onKeyDown={event => {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) submit(event)
        }} />
      <div>
        <small><kbd>Shift</kbd> + <kbd>Enter</kbd> for a new line</small>
        <button aria-label="Send message" disabled={busy || !draft.trim()}>
          <svg viewBox="0 0 24 24"><path d="M12 20V4m-7 7 7-7 7 7" /></svg>
        </button>
      </div>
    </form>
  )
}
