import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowDownToLine,
  Check,
  CircleCheck,
  FileCode2,
  GitBranch,
  History,
  LoaderCircle,
  Plus,
  X,
} from 'lucide-react'
import { api, csrf, type Change, type Run, type Session, type Summary } from './api'
import { Launch } from './Launch'
import './style.css'

const labels: Record<string, string> = {
  running: 'Running',
  review: 'Awaiting review',
  published: 'Published',
  rejected: 'Rejected',
  failed: 'Failed',
  queued: 'Queued',
  generate: 'Generating',
  test: 'Testing',
  ready: 'Verified',
  dispatched: 'Dispatched',
  claimed: 'Claimed',
  reclaimed: 'Lease reclaimed',
  testing: 'Testing started',
  verified: 'Verified',
}
const date = (value: string) =>
  new Date(value).toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  })
const time = (value: string) => new Date(value).toLocaleTimeString('en-US', { hourCycle: 'h23' })
const problem = (error: unknown) => (error instanceof Error ? error.message : 'Service unavailable')

function Status({ state }: { state: string }) {
  return (
    <span className={`status ${state}`}>
      <i />
      {labels[state] ?? state}
    </span>
  )
}

function FileDiff({ file }: { file: Change }) {
  const failed = file.reason === 'tests_failed' ? file.cases[file.passed] : undefined
  return (
    <article>
      <header>
        <FileCode2 size={16} />
        <strong>{file.path}</strong>
        <span className="push" />
        {file.step === 'ready' ? (
          <span className="pass">
            <CircleCheck size={15} />
            {file.passed}/{file.total} tests passed
          </span>
        ) : (
          <Status state={file.step} />
        )}
      </header>
      {file.diff.length ? (
        <pre>
          {file.diff.map((line, index) => (
            <span
              key={index}
              className={
                line.startsWith('@@')
                  ? 'hunk'
                  : line.startsWith('+')
                    ? 'add'
                    : line.startsWith('-')
                      ? 'del'
                      : ''
              }
            >
              {line.startsWith('@@') ? (
                line
              ) : (
                <>
                  <b>{line[0]}</b>
                  {line.slice(1)}
                </>
              )}
              {'\n'}
            </span>
          ))}
        </pre>
      ) : (
        file.step !== 'failed' && <p className="waiting">{labels[file.step]}</p>
      )}
      {file.step === 'failed' && (
        <p className="waiting failed">
          {failed ? (
            <>
              First failing input <code>{failed[0]}</code> · Expected <code>{failed[1]}</code>
            </>
          ) : (
            file.reason.replaceAll('_', ' ')
          )}
        </p>
      )}
      <details className="cases">
        <summary>Test cases for {file.path}</summary>
        <table>
          <thead>
            <tr>
              <th>Input</th>
              <th>Expected</th>
            </tr>
          </thead>
          <tbody>
            {file.cases.map(([input, expected], index) => (
              <tr key={index}>
                <td>{input}</td>
                <td>{expected}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </article>
  )
}

function Audit({ run }: { run: Run }) {
  return (
    <details>
      <summary>Run details</summary>
      <p>Run ID: {run.id}</p>
      {run.base_commit && (
        <p>
          Submitted Git base: <code>{run.base_commit}</code>
        </p>
      )}
      {run.changes.map((file) => (
        <p key={file.path}>
          {file.path} · Base v{file.version} · Attempt {file.attempt} · Fence {file.fence}
        </p>
      ))}
      {run.receipt && (
        <p>
          Publication SHA-256: <code>{run.receipt}</code>
        </p>
      )}
      <ol>
        {run.events.map((event, index) => (
          <li key={index}>
            <time>{time(event.created)}</time> {labels[event.code] ?? event.code} · {event.path}
          </li>
        ))}
      </ol>
    </details>
  )
}

function Review({
  run,
  canReview,
  busy,
  decide,
}: {
  run: Run
  canReview: boolean
  busy: boolean
  decide: (approve: boolean) => void
}) {
  return (
    <>
      <div className="meta">
        <GitBranch size={16} />
        {run.name} <span>/</span>{' '}
        {run.base_commit ? (
          <code title={run.base_commit}>Base {run.base_commit.slice(0, 12)}</code>
        ) : run.live ? (
          'Bedrock'
        ) : (
          'Example'
        )}{' '}
        <span>/</span> {date(run.created)}
      </div>
      <h1>{run.goal}</h1>
      <div className="actions">
        <Status state={run.state} />
        <span className="muted">
          {run.changes.length} {run.changes.length === 1 ? 'file' : 'files'}
        </span>
        <span className="push" />
        {run.state === 'review' && canReview && (
          <>
            <button disabled={busy} onClick={() => decide(false)}>
              <X size={15} />
              Reject
            </button>
            <button className="primary" disabled={busy} onClick={() => decide(true)}>
              <Check size={16} />
              Approve and publish
            </button>
          </>
        )}
        {run.state === 'published' && (
          <>
            <a className="patch" href={`/api/runs/${run.id}/patch`}>
              Download patch
            </a>
            <a className="primary" href={`/api/runs/${run.id}/archive`}>
              <ArrowDownToLine size={16} />
              Download source
            </a>
          </>
        )}
      </div>
      {run.state === 'failed' && (
        <p role="alert">Run failed. The workspace is unchanged. Check run details.</p>
      )}
      {run.changes.map((file) => (
        <FileDiff key={file.path} file={file} />
      ))}
      <Audit run={run} />
    </>
  )
}

function runId() {
  const hash = location.hash.slice(1)
  return /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(hash) ? hash : ''
}

function App() {
  const [session, setSession] = useState<Session>()
  const [id, setId] = useState(runId)
  const [run, setRun] = useState<Run>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, refresh] = useState(0)
  useEffect(() => {
    const update = () => {
      setId(runId())
      setError('')
      setRun(undefined)
    }
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  useEffect(() => {
    let stopped = false
    let timer: number
    async function load(poll = false) {
      try {
        const [account, current] = await Promise.all([
          poll ? undefined : api.session(),
          id ? api.detail(id) : undefined,
        ])
        if (stopped) return
        if (account) setSession(account)
        setRun(current)
        if (current?.state === 'running') {
          timer = window.setTimeout(() => void load(true), 1000)
        } else if (poll) {
          const updated = await api.session()
          if (!stopped) setSession(updated)
        }
      } catch (cause) {
        if (!stopped) setError(problem(cause))
      }
    }
    void load()
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [id, revision])
  async function perform(action: () => Promise<Summary>) {
    setBusy(true)
    setError('')
    try {
      location.hash = (await action()).id
    } catch (cause) {
      setError(problem(cause))
    } finally {
      setBusy(false)
      refresh((value) => value + 1)
    }
  }
  return (
    <>
      <nav>
        <a href="#" className="brand">
          <span className="mark">
            <i />
            <i />
            <i />
          </span>
          Relay
        </a>
        <span className="separator">/</span>
        {session?.tenant}
        <span className="push" />
        <span>{session?.name}</span>
        {session && session.name !== 'local-reviewer' && (
          <form method="post" action="/logout/">
            <input type="hidden" name="csrfmiddlewaretoken" value={csrf()} />
            <button>Sign out</button>
          </form>
        )}
      </nav>
      <div className="layout">
        <aside>
          <a className="new" href="#">
            <Plus size={16} />
            New run
          </a>
          <h2>
            <History size={15} />
            Recent runs
          </h2>
          <div className="history">
            {session?.runs.map((item) => (
              <a className={item.id === id ? 'selected' : ''} key={item.id} href={`#${item.id}`}>
                <strong>{item.name}</strong>
                <div>
                  <Status state={item.state} />
                  <time>{date(item.created)}</time>
                </div>
              </a>
            ))}
            {!session?.runs.length && <p>No runs yet</p>}
          </div>
        </aside>
        <main>
          {error && (
            <p role="alert">
              {error}{' '}
              <button
                onClick={() => {
                  setError('')
                  refresh((value) => value + 1)
                }}
              >
                Refresh
              </button>
            </p>
          )}
          {session && !id ? (
            <Launch session={session} busy={busy} start={perform} />
          ) : session && run && run.id === id ? (
            <Review
              run={run}
              busy={busy}
              canReview={session.review}
              decide={(approve) => perform(() => api.decide(id, { approve }))}
            />
          ) : (
            !error && <LoaderCircle className="loading" />
          )}
        </main>
      </div>
    </>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
