/*
 * Owner:     Perry Johnson
 * Branch:    perry/student-api-integration
 * What:      Student UI on the real backend: see assigned DNS scenario, Launch Lab,
 *            get the real SSH command, Reset Lab, submit root cause + fix,
 *            request validation, see PASS/FAIL.
 * Auth:      Deferred (Sprint 3). The student picks their name; no login.
 */
import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'

const STATE_LABEL = {
  not_created: 'No lab running', launching: 'Starting…', running: 'Lab running', resetting: 'Resetting…',
  failed: 'Lab error', stopped: 'Lab stopped',
}

function errorText(error) {
  return error && error.message ? error.message : 'Something went wrong.'
}

function Dashboard({ student, setStudent, onOpenLab }) {
  const [names, setNames] = useState([])
  const [typed, setTyped] = useState(student)
  const [assignments, setAssignments] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => { api.listStudents().then(setNames).catch(() => {}) }, [])

  const load = useCallback(() => {
    if (!student) { setAssignments(null); return }
    setError('')
    api.listAssignments(student).then(setAssignments).catch((e) => { setAssignments(null); setError(errorText(e)) })
  }, [student])
  useEffect(load, [load])

  return (
    <main className="page">
      <section className="hero">
        <p className="eyebrow">DiagNet Environment</p>
        <h1>Student Dashboard</h1>
        <p>Your assigned troubleshooting scenarios.</p>
      </section>

      <section className="card">
        <label htmlFor="student-name">Your name</label>
        <div className="row">
          <input id="student-name" list="student-names" value={typed} onChange={(e) => setTyped(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && setStudent(typed.trim())} placeholder="Name used on your assignment" />
          <datalist id="student-names">{names.map((n) => <option key={n} value={n} />)}</datalist>
          <button onClick={() => setStudent(typed.trim())}>Show my assignments</button>
        </div>
        <p className="muted small">No login in Sprint 3: pick the name your instructor assigned the scenario to.</p>
      </section>

      {error && <section className="note error" role="alert">{error}</section>}
      {assignments && assignments.length === 0 && <section className="note">No scenarios are assigned to {student} yet.</section>}
      {(assignments || []).map((a) => (
        <section className="card spaced" key={a.id}>
          <div className="row between">
            <div>
              <h2>{a.scenario_title}</h2>
              <p className="muted">{a.problem_description}</p>
            </div>
            <span className="badge">{a.attempt_status ? a.attempt_status.replace('-', ' ') : 'assigned'}</span>
          </div>
          <div className="meta-grid">
            <div><strong>Difficulty</strong><span>{a.difficulty}</span></div>
            <div><strong>Due</strong><span>{a.due_date || 'No due date'}</span></div>
            <div><strong>Access</strong><span>SSH</span></div>
          </div>
          <button onClick={() => onOpenLab(a)}>{a.attempt_id ? 'Open Lab' : 'Start Assignment'}</button>
        </section>
      ))}
    </main>
  )
}

function Lab({ assignment, onBack }) {
  const [attempt, setAttempt] = useState(null)
  const [busy, setBusy] = useState('')
  const [message, setMessage] = useState({ kind: '', text: '' })
  const [rootCause, setRootCause] = useState('')
  const [fix, setFix] = useState('')
  const [copied, setCopied] = useState(false)

  const flash = (kind, text) => setMessage({ kind, text })

  // Load (or create) the attempt, then keep status fresh while the page is open.
  useEffect(() => {
    let cancelled = false
    async function init() {
      try {
        const base = assignment.attempt_id ? await api.getStatus(assignment.attempt_id) : await api.createAttempt(assignment.id)
        if (!cancelled) setAttempt(base)
      } catch (e) { if (!cancelled) flash('error', errorText(e)) }
    }
    init()
    return () => { cancelled = true }
  }, [assignment])

  useEffect(() => {
    if (!attempt) return undefined
    const timer = setInterval(() => api.getStatus(attempt.id).then(setAttempt).catch(() => {}), 5000)
    return () => clearInterval(timer)
  }, [attempt && attempt.id])

  async function run(name, action, success) {
    setBusy(name)
    flash('', '')
    try {
      const updated = await action()
      setAttempt(updated)
      if (success) flash('ok', success)
      return updated
    } catch (e) { flash('error', errorText(e)); return null } finally { setBusy('') }
  }

  const launch = () => run('launch', () => api.launch(attempt.id), 'Lab is running. Connect with the SSH command below.')
  const reset = () => {
    if (!window.confirm('Reset the lab to its original broken state? Changes you made in the lab will be lost.')) return
    run('reset', () => api.reset(attempt.id), 'Lab reset to its original broken state.')
  }
  const endLab = () => {
    if (!window.confirm('End this lab? You can launch it again later.')) return
    run('stop', () => api.stop(attempt.id), 'Lab stopped.')
  }
  const submit = () => run('submit', () => api.submitDiagnosis(attempt.id, rootCause, fix), 'Diagnosis saved. You can request validation now.')
  const validate = async () => {
    const updated = await run('validate', () => api.validate(attempt.id))
    if (updated) flash(updated.validation.status === 'pass' ? 'ok' : 'error', updated.validation.message)
  }

  function copySSH() {
    navigator.clipboard?.writeText(attempt.ssh_command)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  if (!attempt) {
    return (
      <main className="page">
        <button className="ghost" onClick={onBack}>← Dashboard</button>
        <section className="note" role={message.kind === 'error' ? 'alert' : 'status'}>{message.text || 'Loading your attempt…'}</section>
      </main>
    )
  }

  const live = attempt.lab_state === 'running'
  const done = attempt.status === 'completed'
  const verdict = attempt.validation.status

  return (
    <main className="page">
      <button className="ghost" onClick={onBack}>← Dashboard</button>
      <section className="hero compact">
        <p className="eyebrow">Lab · {STATE_LABEL[attempt.lab_state] || attempt.lab_state}</p>
        <h1>{attempt.scenario_title}</h1>
      </section>

      <div className="two-col">
        <section className="card">
          <h2>Problem Ticket</h2>
          <p>{attempt.problem_description}</p>

          <h3>SSH Access</h3>
          {live ? (
            <>
              <div className="command" data-testid="ssh-command">{attempt.ssh_command}</div>
              <p className="muted small">Password: <code>{attempt.ssh_password}</code> (demo password, temporary for Sprint 3)</p>
              <div className="button-row left">
                <button onClick={copySSH}>{copied ? 'Copied' : 'Copy SSH Command'}</button>
                <button className="secondary" disabled={!!busy} onClick={endLab}>End Lab</button>
              </div>
            </>
          ) : done ? (
            <p className="muted">This attempt is complete and its lab has been shut down.</p>
          ) : (
            <>
              <p className="muted">Launch the lab to get your SSH connection details.</p>
              <button disabled={!!busy} onClick={launch}>{busy === 'launch' ? 'Starting lab…' : 'Launch Lab'}</button>
            </>
          )}

          <h3>Student Instructions</h3>
          <ol>
            <li>Launch the lab and copy the SSH command.</li>
            <li>Open your own terminal and connect.</li>
            <li>Troubleshoot the problem without suggested commands from DNE.</li>
            <li>Return here, describe the root cause and fix, then request validation.</li>
          </ol>
        </section>

        <section className="card">
          <h2>Submit Diagnosis</h2>
          <label htmlFor="root-cause">Root cause</label>
          <textarea id="root-cause" value={rootCause} disabled={done} onChange={(e) => setRootCause(e.target.value)} placeholder="What caused the issue?" />
          <label htmlFor="fix">Fix applied</label>
          <textarea id="fix" value={fix} disabled={done} onChange={(e) => setFix(e.target.value)} placeholder="What did you change?" />
          <div className="button-row">
            <button className="secondary" disabled={!live || !!busy} onClick={reset}>{busy === 'reset' ? 'Resetting…' : 'Reset Lab'}</button>
            <button className="secondary" disabled={done || !!busy || !rootCause.trim() || !fix.trim()} onClick={submit}>Submit Diagnosis</button>
            <button disabled={!live || !!busy || !attempt.diagnosis_submitted} onClick={validate}>{busy === 'validate' ? 'Validating…' : 'Request Validation'}</button>
          </div>
          {!attempt.diagnosis_submitted && live && <p className="muted small">Submit your diagnosis to unlock validation.</p>}

          {verdict !== 'not_submitted' && (
            <div className={`result result-${verdict}`} role="status" data-testid="validation-result">
              <strong>{verdict === 'pass' ? 'PASS' : 'FAIL'}</strong>
              <span>{attempt.validation.message}</span>
            </div>
          )}
          {message.text && <p className={`status ${message.kind}`} role={message.kind === 'error' ? 'alert' : 'status'}>{message.text}</p>}
        </section>
      </div>
    </main>
  )
}

export default function App() {
  const [student, setStudentState] = useState(() => { try { return localStorage.getItem('dne.student') || '' } catch { return '' } })
  const [assignment, setAssignment] = useState(null)
  const setStudent = (name) => { setStudentState(name); try { localStorage.setItem('dne.student', name) } catch { /* ignore */ } }

  return assignment
    ? <Lab assignment={assignment} onBack={() => setAssignment(null)} />
    : <Dashboard student={student} setStudent={setStudent} onOpenLab={setAssignment} />
}
