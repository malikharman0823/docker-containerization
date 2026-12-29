import { useEffect, useState } from 'react'
import Sidebar from './components/Sidebar'
import ChatWindow from './components/ChatWindow'
import ChatInput from './components/ChatInput'
import { api } from './services/api'
import './App.css'

async function connections() {
  const [backend, model] = await Promise.allSettled([api.health(), api.model()])
  return { backend: backend.status === 'fulfilled', model: model.value }
}

async function loadChat(id) {
  if (!id) {
    try {
      id = (await api.current()).id
    } catch (error) {
      if (error.status !== 404) throw error
    }
  }
  let messages
  if (id) {
    try {
      messages = await api.messages(id)
    } catch (error) {
      if (error.status !== 404) throw error
    }
  }
  const sessions = await api.sessions()
  if (!messages) {
    id = sessions[0]?.id
    messages = id ? await api.messages(id) : []
  }
  return { sessions, id, messages }
}

export default function App() {
  const [chat, setChat] = useState({ sessions: [], messages: [] })
  const { sessions, id, messages } = chat
  const [status, setStatus] = useState({})
  const [busy, setBusy] = useState(true)
  const [pending, setPending] = useState('')
  const [draft, setDraft] = useState('')
  const [error, setError] = useState('')
  const [open, setOpen] = useState(false)
  const active = sessions.find(session => session.id === id)

  useEffect(() => {
    let ignore = false
    loadChat().then(data => {
      if (!ignore) setChat(data)
    }).catch(err => {
      if (!ignore) setError(err.message)
    }).finally(() => {
      if (!ignore) setBusy(false)
    })
    function check() {
      connections().then(data => { if (!ignore) setStatus(data) })
    }
    check()
    const timer = setInterval(check, 30000)
    return () => {
      ignore = true
      clearInterval(timer)
    }
  }, [])

  async function run(action) {
    if (busy) return false
    setBusy(true)
    setError('')
    try {
      await action()
      return true
    } catch (err) {
      setError(err.message)
      connections().then(setStatus)
      return false
    } finally {
      setBusy(false)
      setPending('')
    }
  }

  async function select(next) {
    const data = await loadChat(next)
    setChat(data)
    if (data.id !== id) setDraft('')
    setOpen(false)
  }

  function send(text) {
    run(async () => {
      let target = id
      if (!target) {
        const session = await api.create()
        target = session.id
        setChat({ sessions: [session, ...sessions], id: target, messages: [] })
      }
      setPending(text)
      setDraft('')
      try {
        const reply = await api.send(target, text)
        setChat(previous => ({ ...previous, messages: [...messages, reply.user_message, reply.assistant_message] }))
      } catch (err) {
        // The server may have saved the prompt before generation failed.
        setDraft(text)
        const data = await loadChat(target)
        setChat(data)
        const saved = data.messages.slice(messages.length).some(m => m.role === 'user' && m.content === text)
        if (data.id !== target || saved) setDraft('')
        throw err
      } finally {
        setPending('')
      }
      const updated = await api.sessions()
      setChat(previous => ({ ...previous, sessions: updated }))
    })
  }

  function refresh() {
    connections().then(setStatus)
    run(() => select(id))
  }

  return (
    <div className={open ? 'app open' : 'app'} onKeyDown={event => {
      if (event.key === 'Escape') setOpen(false)
    }}>
      {open && <button className="overlay mobile" onClick={() => setOpen(false)} aria-label="Close menu" />}
      <Sidebar sessions={sessions} active={id} busy={busy} status={status}
        refresh={refresh} close={() => setOpen(false)}
        onSelect={next => run(() => select(next))}
        onNew={() => run(async () => select((await api.create()).id))}
        onRename={(key, name) => run(async () => {
          const updated = await api.rename(key, name)
          setChat({ ...chat, sessions: sessions.map(s => s.id === key ? updated : s) })
        })}
        onDelete={key => run(async () => {
          await api.remove(key)
          await select(key === id ? sessions.find(s => s.id !== key)?.id : id)
        })} />
      <main>
        <header>
          <button className="mobile" aria-label="Open sidebar" onClick={() => setOpen(true)}>☰</button>
          <strong>{active?.title || 'New chat'}</strong>
          <code title="Configured model">
            <svg viewBox="0 0 24 24"><path d="M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5m-9 5v10" /></svg>
            {status.model?.model || active?.model_name || 'Model unavailable'}
          </code>
        </header>
        <ChatWindow key={id} messages={messages} pending={pending} busy={busy}
          suggest={text => {
            setDraft(text)
            document.querySelector('.composer textarea').focus()
          }}
          edit={(key, text) => run(async () => {
            const updated = await api.edit(key, text)
            setChat({ ...chat, messages: messages.map(m => m.id === key ? updated : m) })
          })}
          remove={key => run(async () => {
            await api.deleteMessage(key)
            setChat({ ...chat, messages: messages.filter(m => m.id !== key) })
          })} />
        {error && <div role="alert">{error}<button disabled={busy} onClick={refresh}>Refresh</button></div>}
        <ChatInput draft={draft} setDraft={setDraft} send={send} busy={busy} />
      </main>
    </div>
  )
}
