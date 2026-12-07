import { useLayoutEffect, useRef, useState } from 'react'

import { request } from './api.js'

export const stages = [
  { value: 'open', label: 'To Do' },
  { value: 'in_progress', label: 'In Progress' },
  { value: 'review', label: 'Review' },
  { value: 'done', label: 'Done' },
]

export function stageFor(status) {
  switch (status.trim().toLowerCase().replaceAll(/[\s-]+/g, '_')) {
    case 'in_progress':
    case 'doing':
      return 'in_progress'
    case 'review':
    case 'in_review':
      return 'review'
    case 'done':
    case 'closed':
      return 'done'
    default:
      return 'open'
  }
}

export function Brand() {
  return (
    <span className="brand">
      <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
      Relay
    </span>
  )
}

export function StatusOptions() {
  return stages.map(({ value, label }) => <option key={value} value={value}>{label}</option>)
}

export function ErrorMessage({ message }) {
  return message && <p className="message-error" role="alert">{message}</p>
}

export function Dialog({ title, onClose, children, wide = false }) {
  const ref = useRef(null)

  useLayoutEffect(() => {
    const dialog = ref.current
    const trigger = document.activeElement
    dialog.showModal()
    return () => {
      dialog.close()
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus()
    }
  }, [])

  return (
    <dialog
      ref={ref}
      className={wide ? 'dialog dialog-wide' : 'dialog'}
      aria-labelledby="dialog-title"
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div className="dialog-frame">
        <header className="dialog-header">
          <h2 id="dialog-title">{title}</h2>
          <button className="icon-button" type="button" aria-label="Close dialog" onClick={onClose}>×</button>
        </header>
        {children}
      </div>
    </dialog>
  )
}

export function CreateDialog({ stage, onClose, onCreate }) {
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [drafting, setDrafting] = useState(false)
  const [draftError, setDraftError] = useState('')
  const [draftReady, setDraftReady] = useState(false)
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [priority, setPriority] = useState('medium')
  const [subtasks, setSubtasks] = useState([])
  const project = stage === undefined

  async function generateDraft(event) {
    event.preventDefault()
    const note = new FormData(event.currentTarget).get('note')
    setDrafting(true)
    setDraftError('')
    setDraftReady(false)
    try {
      const draft = await request('/ai/draft-ticket', { method: 'POST', body: { note } })
      setTitle(draft.title)
      setDescription(draft.description)
      setPriority(draft.priority)
      setSubtasks(draft.subtasks.map((text, id) => ({ id, text })))
      setError('')
      setDraftReady(true)
    } catch (problem) {
      setDraftError(problem.message)
    } finally {
      setDrafting(false)
    }
  }

  async function submit(event) {
    event.preventDefault()
    if (drafting || saving) return
    const values = Object.fromEntries(new FormData(event.currentTarget))
    if (!project) values.subtasks = subtasks.map(({ text }) => text)
    setSaving(true)
    setError('')
    try {
      await onCreate(values)
    } catch (problem) {
      setError(problem.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog title={project ? 'New project' : 'New ticket'} onClose={onClose}>
      {!project && (
        <form className="dialog-section grid gap-3 border-b border-rule bg-panel" onSubmit={generateDraft}>
          <div className="entry-form">
            <label className="field-label">
              Rough note
              <input className="field" name="note" maxLength={500} placeholder="Fix the login redirect on mobile" required />
            </label>
            <button className="button button-secondary" disabled={drafting || saving}>
              {drafting ? 'Drafting…' : 'AI Draft'}
            </button>
          </div>
          <ErrorMessage message={draftError} />
          {draftReady && <p className="text-sm text-muted" role="status">Draft ready. Review the fields before creating the ticket.</p>}
        </form>
      )}
      <form className="dialog-section grid gap-4" onSubmit={submit}>
        <label className="field-label">
          {project ? 'Project name' : 'Title'}
          <input
            className="field" name={project ? 'name' : 'title'} value={title}
            onChange={(event) => setTitle(event.target.value)} disabled={drafting} required autoFocus
          />
        </label>
        <label className="field-label">
          Description
          <textarea
            className="field" name="description" rows="3" value={description}
            onChange={(event) => setDescription(event.target.value)} disabled={drafting}
          />
        </label>
        {!project && (
          <div className="grid grid-cols-2 gap-3">
            <label className="field-label">
              Status
              <select className="field" name="status" defaultValue={stage}><StatusOptions /></select>
            </label>
            <label className="field-label">
              Priority
              <select className="field" name="priority" value={priority} disabled={drafting} onChange={(event) => setPriority(event.target.value)}>
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
              </select>
            </label>
          </div>
        )}
        {subtasks.length > 0 && (
          <fieldset className="min-w-0 grid gap-2" disabled={drafting}>
            <legend className="field-label mb-2">Subtasks</legend>
            {subtasks.map(({ id, text }, index) => (
              <div className="flex items-center gap-2" key={id}>
                <input
                  className="field" aria-label={`Subtask ${index + 1}`} value={text} maxLength={160} required
                  onChange={(event) => setSubtasks((current) => current.map((item) => (
                    item.id === id ? { ...item, text: event.target.value } : item
                  )))}
                />
                <button
                  className="icon-button" type="button" aria-label={`Remove subtask ${index + 1}`}
                  onClick={() => setSubtasks((current) => current.filter((item) => item.id !== id))}
                >×</button>
              </div>
            ))}
          </fieldset>
        )}
        <ErrorMessage message={error} />
        <div className="flex flex-wrap justify-end gap-2">
          <button className="button button-secondary" type="button" onClick={onClose}>Cancel</button>
          <button className="button button-primary" disabled={saving || drafting}>
            {saving ? 'Creating…' : project ? 'Create project' : 'Create ticket'}
          </button>
        </div>
      </form>
    </Dialog>
  )
}
