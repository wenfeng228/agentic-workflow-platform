import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ArrowDownToLine, ArrowRight, Check, CircleCheck, FileCode2, GitBranch, History, Layers, LoaderCircle, Play, Plus, X } from 'lucide-react'
import { api, csrf, type Change, type Project, type Run, type Session, type Summary } from './api'
import './style.css'

const labels: Record<string, string> = {
  running: '运行中', review: '待审批', published: '已发布', rejected: '已拒绝', failed: '失败',
  queued: '排队中', generate: '生成变更', test: '执行测试', ready: '已通过',
  dispatched: '已派发', claimed: '领取任务', reclaimed: '过期接管', testing: '开始测试', verified: '验证通过',
}
const date = (value: string) => new Date(value).toLocaleString('zh-CN', {
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
})
const time = (value: string) => new Date(value).toLocaleTimeString('zh-CN', { hour12: false })
const problem = (error: unknown) => error instanceof Error ? error.message : '服务暂不可用'

function Status({ state }: { state: string }) {
  return <span className={`status ${state}`}><i />{labels[state] ?? state}</span>
}

function FileDiff({ file }: { file: Change }) {
  return <article>
    <header><FileCode2 size={16} /><strong>{file.path}</strong>
      <span className="push" />
      {file.step === 'ready' ? <span className="pass"><CircleCheck size={15} />{file.passed}/{file.total} 测试通过</span> : <Status state={file.step} />}
    </header>
    {file.diff.length ? <pre>{file.diff.filter(line => !line.startsWith('@@')).map((line, index) =>
      <span key={index} className={line.startsWith('+') ? 'add' : line.startsWith('-') ? 'del' : ''}>
        <b>{line[0]}</b>{line.slice(1)}{'\n'}
      </span>)}</pre> : <p className="waiting">{file.reason || labels[file.step]}</p>}
  </article>
}

function Audit({ run }: { run: Run }) {
  return <details><summary>运行详情</summary>
    <p>运行 ID　{run.id}</p>
    {run.changes.map(file => <p key={file.path}>{file.path}　基线 v{file.version}　尝试 {file.attempt}　栅栏 {file.fence}</p>)}
    {run.receipt && <p>发布摘要 SHA-256　{run.receipt}</p>}
    <ol>{run.events.map((event, index) => <li key={index}><time>{time(event.created)}</time> {labels[event.code] ?? event.code}　{event.path}</li>)}</ol>
  </details>
}

function Review({ run, canReview, busy, decide }: {
  run: Run; canReview: boolean; busy: boolean; decide: (approve: boolean) => void
}) {
  return <>
    <div className="meta"><GitBranch size={16} />{run.name} <span>/</span> {run.live ? 'Bedrock' : '本地规则'} <span>/</span> {date(run.created)}</div>
    <h1>{run.goal}</h1>
    <div className="actions">
      <Status state={run.state} />
      <span className="muted">{run.changes.length} 个文件</span>
      <span className="push" />
      {run.state === 'review' && canReview && <>
        <button disabled={busy} onClick={() => decide(false)}><X size={15} />拒绝</button>
        <button className="primary" disabled={busy} onClick={() => decide(true)}><Check size={16} />批准并发布</button>
      </>}
      {run.state === 'published' && <a className="primary" href={`/api/runs/${run.id}/archive`}><ArrowDownToLine size={16} />下载源码</a>}
    </div>
    {run.state === 'failed' && <p role="alert">运行失败，工作区未修改。请查看运行详情。</p>}
    {run.changes.map(file => <FileDiff key={file.path} file={file} />)}
    <Audit run={run} />
  </>
}

function Launch({ session, busy, start }: { session: Session; busy: boolean; start: (action: () => Promise<Summary>) => void }) {
  const [goal, setGoal] = useState('')
  const [manifest, setManifest] = useState<File>()
  return <>
    <div className="meta"><Layers size={16} /> 新建运行</div>
    <h1>修复结算规则</h1>
    <p>满 50 元免运费，九折优惠金额按分四舍五入。</p>
    <article className="preview">
      <header><GitBranch size={16} /> checkout <span className="push" />本地规则 · 不调用模型</header>
      <div><FileCode2 size={17} /><strong>shipping.js</strong><span>免运费边界</span></div>
      <div><FileCode2 size={17} /><strong>discount.js</strong><span>优惠金额取整</span></div>
    </article>
    <div className="actions"><small>并行修改 <ArrowRight /> 沙箱测试 <ArrowRight /> 人工审批</small><span className="push" />
      <button className="primary" disabled={busy || !session.edit} onClick={() => start(api.sample)}><Play size={15} />运行示例</button>
    </div>
    {session.model && session.edit && <details><summary>使用 Bedrock 处理自己的项目</summary>
      <form className="upload" onSubmit={event => {
        event.preventDefault()
        if (manifest) start(async () => {
          if (manifest.size > 100000) throw new Error('文件不能超过 100 KB。')
          const project: Project = JSON.parse(await manifest.text())
          return api.submit({ goal, project })
        })
      }}>
        <label>项目清单（JSON）<input type="file" accept=".json" required onChange={event => setManifest(event.target.files?.[0])} /></label>
        <label>修改目标<input maxLength={500} required value={goal} onChange={event => setGoal(event.target.value)} /></label>
        <p>源码和测试用例将发往 Bedrock，可能产生费用。请勿包含敏感信息。</p>
        <button disabled={busy}>发送并运行</button>
      </form>
    </details>}
  </>
}

function App() {
  const [session, setSession] = useState<Session>()
  const [id, setId] = useState(location.hash.slice(1))
  const [run, setRun] = useState<Run>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, refresh] = useState(0)
  useEffect(() => {
    const update = () => { setId(location.hash.slice(1)); setError(''); setRun(undefined) }
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  useEffect(() => {
    let stopped = false
    let timer: number
    async function load() {
      try {
        const [account, current] = await Promise.all([api.session(), id ? api.detail(id) : undefined])
        if (stopped) return
        setSession(account)
        setRun(current)
        if (current?.state === 'running') timer = window.setTimeout(load, 850)
      } catch (cause) { if (!stopped) setError(problem(cause)) }
    }
    void load()
    return () => { stopped = true; window.clearTimeout(timer) }
  }, [id, revision])
  async function perform(action: () => Promise<Summary>) {
    setBusy(true)
    setError('')
    try { location.hash = (await action()).id }
    catch (cause) { setError(problem(cause)) }
    finally { setBusy(false); refresh(value => value + 1) }
  }
  return <>
    <nav><a href="#" className="brand"><span className="mark"><i /><i /><i /></span>Relay</a>
      <span className="separator">/</span>{session?.tenant}<span className="push" />
      <span>{session?.name}</span>
      {session && session.name !== 'local-reviewer' && <form method="post" action="/logout/"><input type="hidden" name="csrfmiddlewaretoken" value={csrf()} /><button>退出</button></form>}
    </nav>
    <div className="layout">
      <aside><a className="new" href="#"><Plus size={16} />新建运行</a>
        <h2><History size={15} />最近运行</h2>
        <div className="history">{session?.runs.map(item => <a className={item.id === id ? 'selected' : ''} key={item.id} href={`#${item.id}`}>
          <strong>{item.name}</strong><div><Status state={item.state} /><time>{date(item.created)}</time></div>
        </a>)}{!session?.runs.length && <p>暂无记录</p>}</div>
      </aside>
      <main>
        {error && <p role="alert">{error} <button onClick={() => { setError(''); refresh(value => value + 1) }}>刷新</button></p>}
        {session && !id ? <Launch session={session} busy={busy} start={perform} /> :
          session && run && run.id === id ? <Review run={run} busy={busy} canReview={session.review} decide={approve => perform(() => api.decide(id, { approve }))} /> :
          !error && <LoaderCircle className="loading" />}
      </main>
    </div>
  </>
}

createRoot(document.getElementById('root')!).render(<App />)
