import { useEffect, useState } from 'react'

import { request, restoreSession, signIn, signOut } from './api.js'
import Board from './Board.jsx'
import { Brand, CreateDialog, ErrorMessage } from './components.jsx'

function Login({ onLogin, initialError }) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(initialError)

  async function submit(event) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setPending(true)
    setError('')
    try {
      await signIn(data.get('email'), data.get('password'))
      onLogin()
    } catch (problem) {
      setError(problem.message)
    } finally {
      setPending(false)
    }
  }

  return (
    <main className="login-main">
      <section className="login-card" aria-labelledby="login-title">
        <h1 id="login-title">Sign in</h1>
        <p className="text-muted">Use your workspace email and password.</p>
        <form className="mt-7 grid gap-4" onSubmit={submit}>
          <label className="field-label">
            Email
            <input className="field" type="email" name="email" autoComplete="username" required />
          </label>
          <label className="field-label">
            Password
            <input className="field" type="password" name="password" autoComplete="current-password" required />
          </label>
          <ErrorMessage message={error} />
          <button className="button button-primary mt-2 w-full" disabled={pending}>
            {pending ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
      </section>
    </main>
  )
}

function Workspace() {
  const [projects, setProjects] = useState(null)
  const [selected, setSelected] = useState('')
  const [loadError, setLoadError] = useState('')
  const [loadAttempt, setLoadAttempt] = useState(0)
  const [creating, setCreating] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    request('/projects', { signal: controller.signal })
      .then((result) => {
        const saved = new URLSearchParams(window.location.search).get('project')
        setProjects(result)
        setSelected(result.some(({ id }) => id === saved) ? saved : result[0]?.id ?? '')
      })
      .catch((problem) => {
        if (!controller.signal.aborted) setLoadError(problem.message)
      })
    return () => controller.abort()
  }, [loadAttempt])

  function select(id) {
    setSelected(id)
    const url = new URL(window.location.href)
    url.searchParams.set('project', id)
    window.history.replaceState(null, '', url)
  }

  async function createProject(data) {
    const project = await request('/projects', { method: 'POST', body: data })
    setProjects((current) => [project, ...(current ?? [])])
    select(project.id)
    setCreating(false)
  }

  const active = projects?.find(({ id }) => id === selected)

  return (
    <main className="shell workspace">
      <div className="workspace-controls">
        <label className="field-label project-picker">
          Project
          <select
            className="field"
            value={selected}
            disabled={!projects?.length}
            onChange={(event) => select(event.target.value)}
          >
            {!projects?.length && <option value="">{projects ? 'No projects' : 'Loading projects…'}</option>}
            {projects?.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
          </select>
        </label>
        <button className="button button-secondary" disabled={projects === null} onClick={() => setCreating(true)}>
          <span className="plus" aria-hidden="true">+</span> New project
        </button>
      </div>

      {loadError ? (
        <section className="empty-panel">
          <ErrorMessage message={loadError} />
          <button className="button button-secondary" onClick={() => {
            setLoadError('')
            setLoadAttempt((current) => current + 1)
          }}>Retry</button>
        </section>
      ) : projects === null ? (
        <p className="workspace-loading" role="status">Loading projects…</p>
      ) : active ? (
        <Board key={active.id} project={active} />
      ) : (
        <section className="empty-panel">
          <h1>No projects yet</h1>
          <p className="text-muted">Create a project to organize its tickets on a board.</p>
        </section>
      )}
      {creating && <CreateDialog onClose={() => setCreating(false)} onCreate={createProject} />}
    </main>
  )
}

export default function App() {
  const [session, setSession] = useState('checking')
  const [sessionError, setSessionError] = useState('')
  const [leaving, setLeaving] = useState(false)

  useEffect(() => {
    let active = true
    const expire = () => {
      setSessionError('Your session expired. Sign in again.')
      setSession('signed-out')
    }
    window.addEventListener('relay:session-expired', expire)
    restoreSession()
      .then((signedIn) => {
        if (active) setSession(signedIn ? 'signed-in' : 'signed-out')
      })
      .catch((problem) => {
        if (!active) return
        setSessionError(problem.message)
        setSession('signed-out')
      })
    return () => {
      active = false
      window.removeEventListener('relay:session-expired', expire)
    }
  }, [])

  async function logout() {
    setSessionError('')
    setLeaving(true)
    try {
      await signOut()
      setSession('signed-out')
    } catch (problem) {
      setSessionError(problem.message)
    } finally {
      setLeaving(false)
    }
  }

  return (
    <>
      <header className="topbar">
        <div className="shell topbar-inner">
          <Brand />
          {session === 'signed-in' && (
            <button className="button button-secondary" onClick={logout} disabled={leaving}>
              {leaving ? 'Signing out…' : 'Sign out'}
            </button>
          )}
        </div>
      </header>
      {session === 'checking' && <p className="shell workspace-loading" role="status">Checking your session…</p>}
      {session === 'signed-out' && <Login initialError={sessionError} onLogin={() => {
        setSessionError('')
        setSession('signed-in')
      }} />}
      {session === 'signed-in' && (
        <>
          {sessionError && <div className="shell pt-4"><ErrorMessage message={sessionError} /></div>}
          <Workspace />
        </>
      )}
    </>
  )
}
