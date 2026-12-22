import { useEffect, useState } from 'react'
import './blind.css'

const controls = [
  ['3pt', 'Three-point attempt', 'three'], ['2pt', 'Two-point attempt', 'two'],
  ['turnover', 'Turnover', 'turnover'], ['ft', 'Free throw', 'ft'], ['pace', 'Pace', 'pace'],
]
const neutral = Object.fromEntries(controls.map(([name]) => [name, 1]))
const sideName = { home: 'Home', away: 'Away' }
const signed = value => (value > 0 ? '+' : '') + value.toFixed(1)

async function currentPrompt(decision) {
  const response = await fetch('/api/blind', decision ? {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(decision),
  } : { cache: 'no-store' })
  const body = await response.json()
  if (!response.ok) throw new Error(body.error || 'Could not load this prompt.')
  return body
}

function Reference({ forecast }) {
  return <section className="blind-reference" aria-label="Uncalibrated baseline">
    <div><div className="blind-kicker">Raw baseline</div><small>{forecast.n} paths · 80% intervals</small></div>
    <div><small>Home win</small><strong>{(forecast.home_win * 100).toFixed(1)}%</strong></div>
    <div><small>Home margin</small><strong>{signed(forecast.margin.mean)}</strong>
      <small>{forecast.margin.low} to {forecast.margin.high}</small></div>
    <div><small>Final total</small><strong>{forecast.total.mean.toFixed(1)}</strong>
      <small>{forecast.total.low} to {forecast.total.high}</small></div>
  </section>
}

function Evidence({ side, data }) {
  return <section className="blind-panel">
    <div className="blind-kicker">{sideName[side]} · {data.half.n} possessions</div>
    <h2>First-half evidence</h2>
    <table><thead><tr><th>Event</th><th>All</th><th>Prior 10</th><th>Last 10</th></tr></thead>
      <tbody>{controls.map(([name, label, field]) => <tr key={name}>
        <th scope="row">{field === 'pace' ? 'Avg. duration' : label}</th>
        {['half', 'previous', 'recent'].map(window => {
          const stats = data[window]
          const value = stats[field]
          const pct = 100 * value / stats.n
          return <td key={window}>{field === 'pace' ? value.toFixed(1) + 's' :
            <><span>{value}/{stats.n}</span><span className="blind-bar"><i style={{ width: pct + '%' }} /></span></>}
          </td>
        })}
      </tr>)}</tbody>
    </table>
    <p>Counts show possessions containing the event. A possession can include multiple events. The two recent windows do not overlap.</p>
  </section>
}

function Decision({ prompt, advance }) {
  const { card, ticket } = prompt
  const [side, setSide] = useState('home')
  const [weights, setWeights] = useState(neutral)
  const [reason, setReason] = useState('')
  const [review, setReview] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const changes = controls.filter(([key]) => weights[key] !== 1)
  const eligible = changes.length > 0 && Boolean(reason.trim())

  async function record() {
    setBusy(true)
    try {
      const adjust = review === 'adjust'
      const next = await currentPrompt({ ticket, action: review, team: adjust ? side : null,
        weights: adjust ? weights : {}, reason: reason.trim() })
      advance(next)
    } catch (err) {
      setBusy(false)
      setError(err.message + ' Refresh to check the saved decision.')
    }
  }

  return <>
    <div className="blind-score">
      {['home', 'away'].map(key => <div key={key} className={'blind-team ' + key}>
        <span>{sideName[key]}{card.offense === key && <small>Ball</small>}</span>
        <strong>{card[key + '_score']}</strong>
      </div>)}
      <div className="blind-clock"><small>Q3 start</small><b>12:00</b></div>
      <Reference forecast={card.forecast} />
    </div>
    <div className="blind-pick">
      <div className="blind-tabs" aria-label="Team to inspect and adjust">
        {['home', 'away'].map(key => <button key={key} type="button" disabled={Boolean(review)}
          aria-pressed={key === side} onClick={() => {
            if (key !== side) { setSide(key); setWeights(neutral); setReason('') }
          }}>
          {sideName[key]}</button>)}
      </div>
      <span>Switching teams clears the current draft.</span>
    </div>
    <div className="blind-columns">
      <Evidence side={side} data={card[side]} />
      <section className="blind-panel">
        <div className="blind-kicker">{sideName[side]} · next 10 team possessions</div>
        <h2>Record your judgment</h2>
        {review ? <div className="blind-review" role="region" aria-label="Confirm decision">
          <h3>{review === 'pass' ? 'Keep the baseline' : 'Adjust ' + sideName[side]}</h3>
          {review === 'adjust' && changes.map(([key,label]) => <div key={key}>
            {label} <b>{weights[key].toFixed(1)}×</b></div>)}
          {reason.trim() && <p>{reason}</p>}
          <p>Your decision will be locked. Results stay hidden until the whole set is complete.</p>
          <div className="blind-actions"><button disabled={busy} onClick={() => setReview(null)}>Back</button>
            <button disabled={busy} className="blind-primary" onClick={record}>{busy ? 'Saving…' : 'Lock decision'}</button></div>
          {error && <p role="alert">{error}</p>}
        </div> : <>
          <p>Weights change sampling tendencies. A higher pace favors shorter possessions.</p>
          {controls.map(([key,label]) => <div className="blind-control" key={key}>
            <span>{label}</span>
            <div role="group" aria-label={label}>{[.8,1,1.2].map(value =>
              <button key={value} type="button" aria-pressed={weights[key] === value}
                onClick={() => setWeights({ ...weights, [key]: value })}>{value.toFixed(1)}×</button>)}</div>
          </div>)}
          <label htmlFor="blind-note">Reason <small>Required for an adjustment</small></label>
          <textarea id="blind-note" maxLength="300" rows="2" value={reason}
            placeholder="What do you expect to carry into Q3?" onChange={e => setReason(e.target.value)} />
          <div className="blind-actions">
            <button onClick={() => setReview('pass')}>Keep baseline</button>
            <button disabled={!eligible} className="blind-primary" onClick={() => setReview('adjust')}>Review change</button>
          </div>
        </>}
      </section>
    </div>
  </>
}

export default function BlindReplay() {
  const [prompt, setPrompt] = useState(null)
  const [error, setError] = useState('')
  const practice = prompt?.cohort === 'practice'
  useEffect(() => {
    document.title = 'Trader Console · Blind replay'
    currentPrompt().then(setPrompt).catch(err => setError(err.message))
  }, [])
  return <main className="blind">
    <div className="blind-wrap">
      <header><div><div className="blind-kicker">Trader Console · {prompt?.cohort || 'offline'}</div>
        <h1>Blind replay</h1>{practice && <small>Fictional games and forecasts · Practice resets when the server stops.</small>}</div>
        {prompt && <div className="blind-progress" aria-live="polite">
          <b>{prompt.card ? 'Case ' + prompt.card.case : 'Set complete'}</b>
          <span>{prompt.done} of {prompt.count} locked</span>
        </div>}
      </header>
      {error ? <p role="alert">{error}</p> : !prompt ? <p>Loading replay…</p>
        : prompt.card ? <Decision key={prompt.ticket} prompt={prompt} advance={setPrompt} />
          : <section className="blind-panel"><h2>Decisions recorded</h2>
              <p>{practice ? 'Practice complete. Restart the server to try again.' :
                'All ' + prompt.count + ' decisions are saved locally. Scoring is a separate step.'}</p></section>}
    </div>
  </main>
}
