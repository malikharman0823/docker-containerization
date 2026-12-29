export default function Sidebar({ sessions, active, busy, onSelect, onNew, onRename, onDelete, status, refresh, close }) {
  const { backend, model } = status
  const ollama = model?.reachable ? (model.installed ? 'Online' : 'Model missing') : 'Offline'
  return (
    <aside>
      <div className="brand">
        <span>&gt;_</span> Bytechat
        <button className="mobile" onClick={close} aria-label="Close sidebar">×</button>
      </div>
      <button className="new" onClick={onNew} disabled={busy}><span>+</span> New chat</button>
      <h2>Recent chats</h2>
      <nav aria-label="Chat history">
        {sessions.map(({ id, title }) => (
          <div key={id} className={active === id ? 'session current' : 'session'}>
            <button disabled={busy} title={title} aria-current={active === id}
                    onClick={() => onSelect(id)}>
              <svg viewBox="0 0 24 24"><path d="M5 4h14q2 0 2 2v10q0 2-2 2H9l-6 4V6q0-2 2-2Z" /></svg>
              <span>{title}</span>
            </button>
            <button disabled={busy} title="Rename chat" onClick={() => {
              const name = window.prompt('Rename chat', title)?.trim()
              if (name && name !== title) onRename(id, name)
            }}>
              <svg viewBox="0 0 24 24"><path d="m4 16 13-13 4 4L8 20l-5 1zM14 6l4 4" /></svg>
            </button>
            <button title="Delete chat" disabled={busy} onClick={() => {
              if (window.confirm('Delete this chat and all its messages?')) onDelete(id)
            }}>
              <svg viewBox="0 0 24 24"><path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7" /></svg>
            </button>
          </div>
        ))}
        {!sessions.length && <small>{busy ? 'Loading chats…' : 'No chats yet'}</small>}
      </nav>
      <div className="status">
        <h2>Connections
          <button disabled={busy} onClick={refresh} title="Refresh connections and history">
            <svg viewBox="0 0 24 24"><path d="M20 10a8 8 0 1 0 0 5M20 4v6h-6" /></svg>
          </button>
        </h2>
        <div>Backend <span className={backend ? 'ok' : ''}>{backend == null ? 'Checking' : backend ? 'Online' : 'Offline'}</span></div>
        <div>Ollama <span className={model?.installed ? 'ok' : ''}>{backend == null ? 'Checking' : ollama}</span></div>
      </div>
    </aside>
  )
}
