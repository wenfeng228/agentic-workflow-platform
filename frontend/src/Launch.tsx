import { useState } from 'react'
import { FileCode2, GitBranch, Play } from 'lucide-react'
import { api, type Project, type Session, type Submission, type Summary } from './api'

type Start = (action: () => Promise<Summary>) => void

async function readFile(file: File) {
  if (file.size > 1048576) throw new Error('Select a JSON file up to 1 MiB.')
  try {
    return JSON.parse(await file.text())
  } catch {
    throw new Error('Could not read JSON. Check the file and try again.')
  }
}

function preview(value: Submission) {
  if (
    !value ||
    typeof value.goal !== 'string' ||
    typeof value.project?.name !== 'string' ||
    typeof value.base_commit !== 'string' ||
    !/^(?:[a-f0-9]{40}|[a-f0-9]{64})$/.test(value.base_commit) ||
    !Array.isArray(value.project.files) ||
    !value.project.files.length ||
    value.project.files.length > 8 ||
    value.project.files.some(
      (file) =>
        typeof file?.path !== 'string' ||
        !Array.isArray(file.cases) ||
        typeof value.proposals?.[file.path] !== 'string',
    )
  ) {
    throw new Error('Choose a review file exported with scripts/pack.py.')
  }
  return value
}

function ImportReview({ busy, start }: { busy: boolean; start: Start }) {
  const [submission, setSubmission] = useState<Submission>()
  const [error, setError] = useState('')
  const [reading, setReading] = useState(false)
  async function select(file?: File) {
    setSubmission(undefined)
    setError('')
    if (!file) return
    setReading(true)
    try {
      setSubmission(preview(await readFile(file)))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Invalid file.')
    } finally {
      setReading(false)
    }
  }
  return (
    <section className="upload">
      <label>
        Review file (JSON)
        <input
          type="file"
          accept=".json"
          disabled={busy || reading}
          onChange={(event) => void select(event.target.files?.[0])}
        />
      </label>
      {error && <p role="alert">{error}</p>}
      {submission && (
        <>
          <p>{submission.goal}</p>
          <article className="preview">
            <header>
              <GitBranch size={16} />
              {submission.project.name} <code>{submission.base_commit.slice(0, 12)}</code>
            </header>
            {submission.project.files.map((file, i) => (
              <div key={i}>
                <FileCode2 size={16} />
                <strong>{file.path}</strong>
                <span>{file.cases.length} cases</span>
              </div>
            ))}
          </article>
          <p>Relay stores the baseline, edits and tests in this workspace. No model call is made.</p>
          <button className="primary" disabled={busy} onClick={() => start(() => api.review(submission))}>
            Verify changes
          </button>
        </>
      )}
    </section>
  )
}

export function Launch({ session, busy, start }: { session: Session; busy: boolean; start: Start }) {
  const [goal, setGoal] = useState('')
  const [manifest, setManifest] = useState<File>()
  if (!session.edit)
    return (
      <>
        <h1>Review queue</h1>
        <p>Select a recent run to inspect changes. Only editors can submit new work.</p>
      </>
    )
  return (
    <>
      <h1>Review a rule change</h1>
      <p>Check JavaScript rules against integer examples, inspect the diff and export an approved patch.</p>
      <section className="instructions">
        In the directory with your edited rules, map each filename to input and expected output pairs.
        <pre>{'{"fee.js": [[49, 49], [51, 50]]}'}</pre>
        Save this as <code>cases.json</code> and run
        <pre>python /path/to/relay/scripts/pack.py cases.json --goal "Cap fees at 50" &gt; review.json</pre>
      </section>
      <ImportReview busy={busy} start={start} />
      <div className="example">
        <div>
          <strong>Try the checkout example</strong>
          <br />
          Fix a free-shipping threshold and discount rounding.
        </div>
        <button disabled={busy} onClick={() => start(api.sample)}>
          <Play size={15} />
          Run example
        </button>
      </div>
      {session.model && (
        <details>
          <summary>Generate changes with Amazon Bedrock</summary>
          <form
            className="upload"
            onSubmit={(event) => {
              event.preventDefault()
              if (manifest)
                start(async () => {
                  const project: Project = await readFile(manifest)
                  return api.submit({ goal, project })
                })
            }}
          >
            <label>
              Project manifest (JSON)
              <input
                type="file"
                accept=".json"
                required
                onChange={(event) => setManifest(event.target.files?.[0])}
              />
            </label>
            <label>
              Change goal
              <input
                maxLength={500}
                required
                value={goal}
                onChange={(event) => setGoal(event.target.value)}
              />
            </label>
            <p>
              Bedrock receives the goal, source and tests. Calls may incur charges. Remove secrets before
              submitting.
            </p>
            <button disabled={busy}>Generate and test</button>
          </form>
        </details>
      )}
    </>
  )
}
