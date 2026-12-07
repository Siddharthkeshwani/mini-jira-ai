import { useEffect, useState } from 'react'

import { request } from './api.js'
import { Dialog, ErrorMessage, stageFor, StatusOptions } from './components.jsx'

const formatDate = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' })

function EntryForm({ label, action, onAdd, multiline = false }) {
  const [value, setValue] = useState('')
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const Control = multiline ? 'textarea' : 'input'

  async function submit(event) {
    event.preventDefault()
    setPending(true)
    setError('')
    try {
      await onAdd(value)
      setValue('')
    } catch (problem) {
      setError(problem.message)
    } finally {
      setPending(false)
    }
  }

  return (
    <form className={multiline ? 'grid gap-2' : 'entry-form'} onSubmit={submit}>
      <label className="field-label">
        <span className={multiline ? undefined : 'sr-only'}>{label}</span>
        <Control
          className="field"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          rows={multiline ? 2 : undefined}
          placeholder={multiline ? undefined : label}
          required
        />
      </label>
      <button className="button button-secondary justify-self-start" disabled={pending}>
        {pending ? 'Saving…' : action}
      </button>
      <ErrorMessage message={error} />
    </form>
  )
}

function SubtaskTree({ parentId, byParent, busy, onToggle, onOpen }) {
  const children = byParent.get(parentId) ?? []
  if (!children.length) return null

  return (
    <ul className="subtask-tree">
      {children.map((child) => {
        const done = stageFor(child.status) === 'done'
        return (
          <li key={child.id}>
            <div className="subtask-row">
              <label className="checkbox-target">
                <input
                  type="checkbox"
                  checked={done}
                  disabled={busy.has(child.id)}
                  aria-label={child.title}
                  onChange={(event) => onToggle(child, event.target.checked)}
                />
              </label>
              <button className="subtask-title" data-checked={done} onClick={() => onOpen(child.id)}>
                {child.title}
              </button>
            </div>
            <SubtaskTree parentId={child.id} byParent={byParent} busy={busy} onToggle={onToggle} onOpen={onOpen} />
          </li>
        )
      })}
    </ul>
  )
}

export default function TicketDialog({ ticket, byParent, onClose, onOpen, onAdd, onUpdate }) {
  const [comments, setComments] = useState(null)
  const [commentError, setCommentError] = useState('')
  const [commentsAttempt, setCommentsAttempt] = useState(0)
  const [changeError, setChangeError] = useState('')
  const [busy, setBusy] = useState(() => new Set())
  const commentsPath = `/tickets/${ticket.id}/comments`

  useEffect(() => {
    const controller = new AbortController()
    request(commentsPath, { signal: controller.signal })
      .then(setComments)
      .catch((error) => {
        if (!controller.signal.aborted) setCommentError(error.message)
      })
    return () => controller.abort()
  }, [commentsPath, commentsAttempt])

  async function move(item, status) {
    setChangeError('')
    setBusy((pending) => new Set(pending).add(item.id))
    try {
      const next = await request(`/tickets/${item.id}`, { method: 'PATCH', body: { status } })
      onUpdate(next)
    } catch (error) {
      setChangeError(error.message)
    } finally {
      setBusy((pending) => {
        const next = new Set(pending)
        next.delete(item.id)
        return next
      })
    }
  }

  function addSubtask(title) {
    return request(`/tickets/${ticket.id}/subtasks`, { method: 'POST', body: { title } }).then(onAdd)
  }

  async function addComment(body) {
    const comment = await request(commentsPath, { method: 'POST', body: { body } })
    setComments((current) => [comment, ...(current ?? []).filter(({ id }) => id !== comment.id)])
  }

  const children = byParent.get(ticket.id) ?? []
  return (
    <Dialog title={ticket.title} onClose={onClose} wide>
      <div className="dialog-section grid gap-5">
        <div className="flex flex-wrap items-end justify-between gap-3">
          {ticket.parent_id && (
            <button className="button button-secondary" onClick={() => onOpen(ticket.parent_id)}>Parent ticket</button>
          )}
          <label className="field-label status-field">
            Status
            <select
              className="field"
              value={stageFor(ticket.status)}
              disabled={busy.has(ticket.id)}
              onChange={(event) => move(ticket, event.target.value)}
            >
              <StatusOptions />
            </select>
          </label>
          <dl className="field-label">
            <dt>Priority</dt>
            <dd className="min-h-11 content-center capitalize">{ticket.priority}</dd>
          </dl>
        </div>
        {ticket.description && <p className="ticket-description">{ticket.description}</p>}
        <ErrorMessage message={changeError} />
      </div>

      <section className="dialog-section section-divider" aria-labelledby="subtasks-title">
        <h3 id="subtasks-title">Subtasks</h3>
        {children.length ? (
          <SubtaskTree
            parentId={ticket.id}
            byParent={byParent}
            busy={busy}
            onToggle={(child, done) => move(child, done ? 'done' : 'open')}
            onOpen={onOpen}
          />
        ) : <p className="text-muted text-sm">No subtasks yet.</p>}
        <EntryForm label="Subtask title" action="Add subtask" onAdd={addSubtask} />
      </section>

      <section className="dialog-section section-divider" aria-labelledby="comments-title">
        <h3 id="comments-title">Comments</h3>
        {commentError ? (
          <div className="flex flex-wrap items-center gap-2">
            <ErrorMessage message={commentError} />
            <button className="button button-secondary" onClick={() => {
              setCommentError('')
              setCommentsAttempt((current) => current + 1)
            }}>Retry</button>
          </div>
        ) : comments === null ? (
          <p className="text-muted text-sm" role="status">Loading comments…</p>
        ) : comments.length ? (
          <ul className="comment-list">
            {comments.map((comment) => (
              <li key={comment.id}>
                <time dateTime={comment.created_at}>{formatDate.format(new Date(comment.created_at))}</time>
                <p>{comment.body}</p>
              </li>
            ))}
          </ul>
        ) : <p className="text-muted text-sm">No comments yet.</p>}
        {comments !== null && <EntryForm label="Write a comment" action="Post comment" onAdd={addComment} multiline />}
      </section>
    </Dialog>
  )
}
