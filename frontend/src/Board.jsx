import { useEffect, useMemo, useState } from 'react'

import { request } from './api.js'
import { CreateDialog, ErrorMessage, stageFor, stages } from './components.jsx'
import TicketDialog from './TicketDialog.jsx'

async function loadTickets(projectId, signal) {
  const params = new URLSearchParams({ project_id: projectId, limit: '100' })
  const tickets = []
  for (let offset = 0; ; offset += 100) {
    params.set('offset', offset)
    const page = await request(`/tickets?${params}`, { signal })
    tickets.push(...page.items)
    if (!page.has_more) return [...new Map(tickets.map((ticket) => [ticket.id, ticket])).values()]
  }
}

function TicketCard({ item, children, onOpen }) {
  const completed = children.filter((child) => stageFor(child.status) === 'done').length
  return (
    <button className="ticket-card" onClick={() => onOpen(item.id)}>
      <span className="ticket-title">{item.title}</span>
      {item.description && <span className="ticket-excerpt">{item.description}</span>}
      {!!children.length && (
        <span className="ticket-meta">{completed} of {children.length} subtasks</span>
      )}
    </button>
  )
}

export default function Board({ project }) {
  const [tickets, setTickets] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [loadAttempt, setLoadAttempt] = useState(0)
  const [activeId, setActiveId] = useState(null)
  const [createStage, setCreateStage] = useState(null)

  useEffect(() => {
    const controller = new AbortController()
    loadTickets(project.id, controller.signal)
      .then(setTickets)
      .catch((error) => {
        if (!controller.signal.aborted) setLoadError(error.message)
      })
    return () => controller.abort()
  }, [project.id, loadAttempt])

  const { byParent, lanes, rootCount } = useMemo(() => {
    const byParent = new Map()
    const lanes = Object.fromEntries(stages.map(({ value }) => [value, []]))
    const ids = new Set(tickets?.map(({ id }) => id))
    let rootCount = 0
    for (const item of tickets ?? []) {
      if (item.parent_id && ids.has(item.parent_id)) {
        if (!byParent.has(item.parent_id)) byParent.set(item.parent_id, [])
        byParent.get(item.parent_id).push(item)
      } else {
        lanes[stageFor(item.status)].push(item)
        rootCount += 1
      }
    }
    return { byParent, lanes, rootCount }
  }, [tickets])

  const activeTicket = tickets?.find(({ id }) => id === activeId)

  function addTicket(ticket) {
    setTickets((current) => [ticket, ...(current ?? [])])
  }

  async function createTicket(data) {
    const { subtasks, ...item } = await request('/tickets', { method: 'POST', body: { ...data, project_id: project.id } })
    setTickets((current) => [item, ...subtasks, ...(current ?? [])])
    setCreateStage(null)
  }

  function updateTicket(ticket) {
    setTickets((current) => current.map((item) => item.id === ticket.id ? ticket : item))
  }

  return (
    <>
      <header className="board-heading">
        <div className="min-w-0">
          <h1>{project.name}</h1>
          {project.description && <p className="board-description">{project.description}</p>}
        </div>
        <button
          className="button button-primary shrink-0"
          onClick={() => setCreateStage('open')}
          disabled={tickets === null}
        >
          <span className="plus" aria-hidden="true">+</span> New ticket
        </button>
      </header>

      <div className="board-toolbar">
        <h2>Board</h2>
        {tickets !== null && <span className="board-count" aria-live="polite">{rootCount} {rootCount === 1 ? 'ticket' : 'tickets'}</span>}
      </div>
      {loadError ? (
        <div className="empty-panel">
          <ErrorMessage message={loadError} />
          <button className="button button-secondary" onClick={() => {
            setLoadError('')
            setLoadAttempt((current) => current + 1)
          }}>Retry</button>
        </div>
      ) : (
        <>
          {tickets === null && <p className="sr-only" role="status">Loading tickets…</p>}
          <div className="board-grid" aria-busy={tickets === null}>
            {stages.map(({ value, label }) => (
              <section className="lane" data-stage={value} key={value} aria-labelledby={`lane-${value}`}>
                <header className="lane-header">
                  <div className="lane-label">
                    <h3 id={`lane-${value}`}>{label}</h3>
                    {tickets !== null && <span className="lane-count">{lanes[value].length}</span>}
                  </div>
                  <button
                    className="icon-button"
                    aria-label={`Add ticket to ${label}`}
                    onClick={() => setCreateStage(value)}
                    disabled={tickets === null}
                  >+</button>
                </header>
                <div className="lane-items">
                  {tickets === null ? <div className="ticket-skeleton" aria-hidden="true" /> : (
                    lanes[value].length ? lanes[value].map((item) => (
                      <TicketCard key={item.id} item={item} children={byParent.get(item.id) ?? []} onOpen={setActiveId} />
                    )) : <p className="lane-empty">No tickets</p>
                  )}
                </div>
              </section>
            ))}
          </div>
        </>
      )}
      {createStage !== null && <CreateDialog stage={createStage} onCreate={createTicket} onClose={() => setCreateStage(null)} />}
      {activeTicket && (
        <TicketDialog
          key={activeTicket.id}
          ticket={activeTicket}
          byParent={byParent}
          onClose={() => setActiveId(null)}
          onOpen={setActiveId}
          onAdd={addTicket}
          onUpdate={updateTicket}
        />
      )}
    </>
  )
}
