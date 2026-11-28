import React, {useEffect, useRef, useState} from 'react'
import {API, get, save} from './api'
import {Icon} from './icons'

function MessageText({text}) {
  return <p className="chat-text">{text.split(/(https?:\/\/[^\s]+)/g).map((part, index) =>
    /^https?:\/\//.test(part) ? <a key={index} href={part} target="_blank" rel="noopener noreferrer">{part}</a> : part)}</p>
}

export function ProjectChat({project, user}) {
  const root = 'projects/' + project.id + '/messages/'
  const [messages, setMessages] = useState([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [olderBusy, setOlderBusy] = useState(false)
  const [hasOlder, setHasOlder] = useState(false)
  const [sending, setSending] = useState(false)
  const [readError, setReadError] = useState('')
  const [sendError, setSendError] = useState('')
  const [denied, setDenied] = useState(false)
  const latest = useRef(0)
  const active = useRef(false)
  const blocked = useRef(false)
  const fetching = useRef(false)
  const list = useRef(null)
  const form = useRef(null)
  const followLatest = useRef(true)
  const readOnly = Boolean(project.archived_at)

  function handleError(error) {
    if (!active.current) return
    setReadError(error.message)
    if ([401, 403, 404].includes(error.status)) {
      blocked.current = true
      setDenied(true)
      setMessages([])
    }
  }
  function merge(rows, advance = true) {
    if (!active.current || blocked.current) return
    if (advance && rows.length) latest.current = Math.max(latest.current, ...rows.map(row => row.id))
    setMessages(previous => [...new Map([...previous, ...rows].map(row => [row.id, row])).values()].sort((a, b) => a.id - b.id))
  }
  async function refresh() {
    if (fetching.current || blocked.current) return
    fetching.current = true
    if (active.current) setRefreshing(true)
    try {
      const initial = latest.current === 0
      const data = await get(root + (initial ? '' : '?after=' + latest.current))
      if (!active.current) return
      if (list.current) followLatest.current = list.current.scrollHeight - list.current.scrollTop - list.current.clientHeight < 80
      merge(data.results)
      if (initial) setHasOlder(data.has_older)
      setReadError('')
    } catch (error) { handleError(error) }
    finally {
      fetching.current = false
      if (active.current) { setLoading(false); setRefreshing(false) }
    }
  }
  useEffect(() => {
    active.current = true
    refresh()
    const timer = window.setInterval(() => {if (!document.hidden) refresh()}, 10000)
    return () => {active.current = false; window.clearInterval(timer)}
  }, [root])
  useEffect(() => {
    if (followLatest.current && list.current) list.current.scrollTop = list.current.scrollHeight
  }, [messages])

  async function loadOlder() {
    if (olderBusy || !messages.length) return
    setOlderBusy(true)
    const previousHeight = list.current?.scrollHeight ?? 0
    const previousTop = list.current?.scrollTop ?? 0
    try {
      const data = await get(root + '?before=' + messages[0].id)
      if (!active.current) return
      followLatest.current = false
      merge(data.results, false)
      setHasOlder(data.has_older)
      setReadError('')
      window.requestAnimationFrame(() => {
        if (active.current && list.current) list.current.scrollTop = previousTop + list.current.scrollHeight - previousHeight
      })
    } catch (error) { handleError(error) }
    finally {if (active.current) setOlderBusy(false)}
  }
  async function send(event) {
    event.preventDefault()
    if (sending || blocked.current) return
    const payload = new FormData(event.currentTarget)
    payload.set('text', payload.get('text').trim())
    const file = payload.get('attachment')
    if (!file?.size) payload.delete('attachment')
    if (!payload.get('text') && !payload.has('attachment')) {setSendError('Write a message or attach a work file.'); return}
    if (file?.size > 5 * 1024 * 1024) {setSendError('Files must be 5 MB or smaller.'); return}
    setSending(true)
    setSendError('')
    try {
      const message = await save(root, payload)
      if (!active.current || blocked.current) return
      followLatest.current = true
      // Keep the poll cursor unchanged so simultaneous messages from teammates are fetched too.
      merge([message], false)
      form.current?.reset()
      await refresh()
    } catch (error) {
      if (active.current) setSendError(error.message)
      if ([401, 403, 404].includes(error.status)) handleError(error)
    } finally {if (active.current) setSending(false)}
  }

  return <section className="panel chat-panel">
    <div className="section-title"><div><h2>Team chat</h2><small>Visible to project members</small></div>
      <div className="actions"><button disabled={refreshing || denied} onClick={refresh} aria-label="Refresh chat" title="Updates automatically every 10 seconds">{refreshing ? '…' : 'Refresh'}</button>
        {!loading && !denied && <button className="icon-button" aria-label="Latest messages" title="Latest messages" onClick={() => {if (list.current) list.current.scrollTop = list.current.scrollHeight}}><Icon name="arrow" /></button>}</div></div>
    {readError && <p className="error" role="alert">{readError}</p>}
    {hasOlder && !denied && <button className="chat-history" disabled={olderBusy} onClick={loadOlder}>{olderBusy ? 'Loading…' : 'Load older messages'}</button>}
    <div className="chat-messages" ref={list} role="log" aria-label="Project conversation" aria-live="polite" aria-relevant="additions" tabIndex="0">
      {loading ? <p role="status">Loading…</p> : !messages.length && !denied ? <p className="chat-empty">No messages yet.</p> : null}
      {messages.map(message => <article className={'chat-message' + (message.author === user.id ? ' own' : '')} key={message.id}>
        <div className="chat-message-meta"><strong>{message.author_name}{message.author === user.id ? ' · You' : ''}</strong>
          <time dateTime={message.created_at}>{new Date(message.created_at).toLocaleString([], {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'})}</time></div>
        {message.text && <MessageText text={message.text} />}
        {message.attachment_size > 0 && <a className="chat-file" href={API + root + message.id + '/attachment/'} download>
          <Icon name="attachment" /><span><strong>{message.attachment_name}</strong><small>{Math.max(1, Math.ceil(message.attachment_size / 1024))} KB</small></span></a>}
      </article>)}
    </div>
    {readOnly ? <p className="insight-note">Archived project · chat is read-only.</p> : !denied &&
      <form className="chat-composer" ref={form} onSubmit={send}>
        <label><span className="chat-input-label">Message your team</span><textarea name="text" rows="2" maxLength="4000" placeholder="Type a message…" disabled={sending || loading} /></label>
        <div className="chat-compose-actions"><label>File (5 MB max)<input name="attachment" type="file" disabled={sending || loading}
          accept=".pdf,.png,.jpg,.jpeg,.docx,.xlsx,.pptx,.zip,.txt,.md,.csv,.json,.py,.js,.jsx,.ts,.tsx,.css,.html" /></label>
          <button className="primary" aria-label="Send message" disabled={sending || loading}>{sending ? 'Sending…' : 'Send'}</button></div>
        {sendError && <p className="error" role="alert">{sendError}</p>}
      </form>}
  </section>
}
