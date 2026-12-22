import { useEffect, useRef, useState } from 'react'

const WEIGHTS = [
  ['3pt', '3PT attempt tendency', '3PT'], ['2pt', '2PT attempt tendency', '2PT'],
  ['turnover', 'Turnover tendency', 'Turnovers'], ['pace', 'Pace', 'Duration'],
  ['ft', 'Free-throw tendency', 'FT'],
]
const HORIZONS = ['Rest of game', 'Next 5 team possessions', 'Next 10 team possessions']
const SOURCES = ['All sources', 'news', 'injury_report', 'injury_source_summary']
const STARTS = {
  made_free_throw: 'After a made free throw', made_shot: 'After a made field goal',
  defensive_rebound: 'After a defensive rebound', turnover: 'After a turnover',
  jump_ball: 'After a jump ball', period_start: 'Period start',
}

function ForecastContext({ retrieval }) {
  if (!retrieval) return <span className="eyebrow">GAME FORECAST</span>
  const { start_type, matching_groups, groups, historical_rows } = retrieval
  const detail = `At this start, ${matching_groups} of ${groups} groups match the previous event. ` +
    `${historical_rows.toLocaleString()} historical rows before weighting. Each simulated start gets a new lookup.`
  return <span className="eyebrow" title={detail}>
    {STARTS[start_type] || 'Possession start'} · {matching_groups ? `${groups} KNN groups` : 'No matching start type'}
  </span>
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...options.headers },
  })
  const body = await response.json()
  if (!response.ok) throw new Error(body.error || `Request failed (${response.status})`)
  return body
}

function clockText(seconds) {
  const value = Math.max(0, Math.floor(seconds || 0))
  return `${Math.floor(value / 60)}:${String(value % 60).padStart(2, '0')}`
}

function initialScenario(game) {
  return {
    team: Number(game.home_team_id), horizon: HORIZONS[0], reason: 'Demo hypothesis',
    spread: -6.5, weights: Object.fromEntries(WEIGHTS.map(([name]) => [name, 1])),
  }
}

function Metric({ label, value, baseline }) {
  return <div className="metric">
    <span className="metric-label">{label}</span>
    <strong>{value}</strong>
    {baseline != null && <small>Base {baseline}</small>}
  </div>
}

function Histogram({ title, baseline, scenario, interval }) {
  const base = baseline || {}
  const other = scenario || {}
  const keys = [...new Set([...Object.keys(base), ...Object.keys(other)].map(Number))].sort((a, b) => a - b)
  if (!keys.length) return <div className="chart-empty">Waiting for distribution</div>
  const bins = interval ? Array.from({ length: (keys.at(-1) - keys[0]) / 5 + 1 }, (_, i) => keys[0] + i * 5) : keys
  const max = Math.max(interval ? 0.001 : 1, ...Object.values(base), ...Object.values(other))
  const left = 30; const right = 610; const top = 15; const bottom = 122
  const x = (index) => left + (bins.length === 1 ? 0.5 : index / (bins.length - 1)) * (right - left)
  const y = (count) => bottom - (Number(count || 0) / max) * (bottom - top)
  const points = (values) => bins.map((bin, index) => `${x(index)},${y(values[bin])}`).join(' ')
  const tickCount = Math.min(8, bins.length)
  const ticks = [...new Set(Array.from({ length: tickCount }, (_, index) =>
    Math.round(index * (bins.length - 1) / Math.max(1, tickCount - 1))))]
  return <div className="chart-block">
    <div className="chart-heading"><span>{title}</span><span className="chart-legend"><i className="line-blue" />Base{scenario && <> <i className="line-amber" />Trader</>}</span></div>
    {interval && <div className="forecast-range">
      <span>80% interval <b>{interval[0]} to {interval[1]}</b></span>
      {scenario && <span>Base {interval[2]} to {interval[3]}</span>}
    </div>}
    <svg viewBox="0 0 640 150" preserveAspectRatio="none" role="img" aria-label={`${title} distribution chart`}>
      {[0, 0.5, 1].map((part) => <line key={part} x1={left} x2={right} y1={y(max * part)} y2={y(max * part)} className="grid-line" />)}
      <polyline points={points(base)} className="chart-line baseline-line" />
      {scenario && <polyline points={points(other)} className="chart-line scenario-line" />}
    </svg>
    <div className="chart-axis">{ticks.map((index) => <span key={index} style={{ left: `${x(index) / 640 * 100}%` }}>{bins[index]}</span>)}</div>
    {interval && <div className="chart-scale">5-point bins · peak probability {(100 * max).toFixed(1)}%</div>}
  </div>
}

function GameDesk({ data }) {
  const { game, states, replay, paths_per_side: paths, checkpoint_mode: checkpoints } = data
  const [raw, setRaw] = useState(false)
  const [index, setIndex] = useState(0)
  const [elapsed, setElapsed] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [draft, setDraft] = useState(() => initialScenario(game))
  const [active, setActive] = useState(null)
  const [forecast, setForecast] = useState({ status: 'pending' })
  const anchor = useRef(0)
  const state = states[index]
  const finished = index >= replay.length
  const current = replay[index]
  const offense = current ? (Number(current.offense_team_id) === Number(game.home_team_id) ? game.home_name : game.away_name) : 'Final'

  function jump(target) {
    const next = Math.max(0, Math.min(states.length - 1, target))
    if (checkpoints && next !== index) setActive(null)
    setPlaying(false)
    setIndex(next)
    setElapsed(states[next].feed_elapsed)
  }

  useEffect(() => {
    if (!playing) return undefined
    anchor.current = performance.now() - elapsed * 1000
    const timer = setInterval(() => {
      const now = Math.min(states[states.length - 1].feed_elapsed, (performance.now() - anchor.current) / 1000)
      setElapsed(now)
      let next = 0
      while (next + 1 < states.length && states[next + 1].feed_elapsed <= now) next += 1
      setIndex(next)
      if (next === replay.length) setPlaying(false)
    }, 250)
    return () => clearInterval(timer)
  }, [playing, states, replay.length])

  useEffect(() => {
    if (finished) { setForecast({ status: 'finished' }); return undefined }
    let cancelled = false
    let timer
    const deadline = Date.now() + 120000
    setForecast({ status: 'pending' })
    async function run() {
      try {
        const submitted = await api('/api/forecast', {
          method: 'POST', body: JSON.stringify({ state_index: index, scenario: active }),
        })
        if (cancelled) return
        async function poll() {
          try {
            const result = await api(`/api/forecast/${submitted.request_id}`)
            if (cancelled) return
            if (result.status === 'pending' && Date.now() >= deadline) {
              setForecast({ status: 'failed', error: 'Forecast timed out. Check the simulation service and try another possession.' })
            } else if (result.status === 'pending') timer = setTimeout(poll, 1600)
            else setForecast(result)
          } catch (error) {
            if (!cancelled) setForecast({ status: 'failed', error: error.message })
          }
        }
        poll()
      } catch (error) {
        if (!cancelled) setForecast({ status: 'failed', error: error.message })
      }
    }
    run()
    return () => { cancelled = true; clearTimeout(timer) }
  }, [index, active, finished])

  const ready = forecast.status === 'ready' && forecast.state_index === index
  const baseline = ready ? forecast.result?.[raw ? 'raw_baseline' : 'baseline'] : null
  const scenario = ready ? forecast.result?.[raw ? 'raw_scenario' : 'scenario'] : null
  const shown = scenario || baseline
  const interval = key => checkpoints && shown && [shown[key + '_p10'], shown[key + '_p90'],
    baseline[key + '_p10'], baseline[key + '_p90']]
  const dirty = active && (active.team !== draft.team || active.horizon !== draft.horizon ||
    active.reason !== draft.reason || active.spread !== draft.spread ||
    WEIGHTS.some(([name]) => active.weights[name] !== draft.weights[name]))
  const clock = Math.max(0, state.clock - (elapsed - state.feed_elapsed))
  const q = state.period <= 4 ? `Q${state.period}` : `OT${state.period - 4}`

  return <main className={checkpoints ? 'desk-view checkpoint-view' : 'desk-view'}>
    <section className="scorebar panel">
      <div className="score-teams">
        <div><span className="eyebrow">AWAY</span><strong>{game.away_name}</strong><b>{state.away_score}</b></div>
        <div className="clock-box"><span>{q}</span><strong>{clockText(clock)}</strong><small>{checkpoints
          ? (Number(current.offense_team_id) === Number(game.home_team_id) ? 'Home ball' : 'Away ball')
          : offense + ' offense'}</small></div>
        <div><span className="eyebrow">HOME</span><strong>{game.home_name}</strong><b>{state.home_score}</b></div>
      </div>
      <div className="replay-tools">
        <span className="possession-label">{checkpoints ? 'CHECKPOINT' : 'POSSESSION'} <b>{Math.min(index + 1, replay.length)} / {replay.length}</b></span>
        {checkpoints ? <div className="transport checkpoint-buttons" role="group" aria-label="Replay checkpoint">
          {states.map((start, i) => <button key={i} aria-pressed={i === index}
            title={clockText(start.clock) + ' remaining'} onClick={() => jump(i)}>Q{start.period}</button>)}
        </div> : <div className="transport">
          <button onClick={() => jump(0)} disabled={index === 0} title="Restart replay">↺</button>
          <button onClick={() => jump(index - 1)} disabled={index === 0} title="Previous possession">‹</button>
          <button className="play-button" onClick={() => setPlaying(!playing)} disabled={finished}>{playing ? 'Pause' : 'Replay'}</button>
          <button onClick={() => jump(index + 1)} disabled={finished} title="Next possession">›</button>
        </div>}
        <div className="replay-track"><span style={{ width: `${100 * elapsed / Math.max(1, states.at(-1).feed_elapsed)}%` }} /></div>
        <span className="muted small">{game.game_date}</span>
      </div>
    </section>

    <div className="desk-grid">
      <section className="controls panel">
        <div className="panel-heading"><div><span className="eyebrow">SCENARIO BUILDER</span><h2>Trader assumptions</h2></div><span className="tag">5 controls</span></div>
        <div className="field-grid">
          <label>OFFENSE<select value={draft.team} onChange={(event) => setDraft({ ...draft, team: Number(event.target.value) })}>
            <option value={game.home_team_id}>{game.home_name}</option><option value={game.away_team_id}>{game.away_name}</option>
          </select></label>
          <label>EFFECTIVE FOR<select value={draft.horizon} onChange={(event) => setDraft({ ...draft, horizon: event.target.value })}>
            {HORIZONS.map((horizon) => <option key={horizon}>{horizon}</option>)}
          </select></label>
        </div>
        <div className="slider-grid">
          {WEIGHTS.map(([name, label]) => <label className="slider-field" key={name}
            title={name === 'pace' ? '1× is baseline pace. Higher favors shorter possessions; lower favors longer possessions.' : '1× is baseline tendency. Higher favors possessions with this event; lower favors them less. This is not a target event rate.'}>
            <span><span>{label}</span><b>{Number(draft.weights[name]).toFixed(2)}×</b></span>
            <input type="range" min={name === 'pace' ? 0.25 : 0} max="3" step="0.25"
              value={draft.weights[name]} onChange={(event) => setDraft({ ...draft, weights: { ...draft.weights, [name]: Number(event.target.value) } })} />
          </label>)}
        </div>
        {checkpoints && <aside className="weight-guide">
          <strong>Two ways to read the same {paths} paths</strong>
          <p>Raw counts every path equally. Calibrated reweights final score pairs using errors from earlier seasons at this checkpoint.</p>
          <p>Your controls affect which possessions are sampled. A higher pace favors shorter possessions.</p>
        </aside>}
        <div className="field-grid bottom-fields">
          <label>TRADER REASON<input value={draft.reason} maxLength={120} onChange={(event) => setDraft({ ...draft, reason: event.target.value })} /></label>
          <label>HOME SPREAD <span className="tiny">HYPOTHETICAL</span><input type="number" step="0.5" value={draft.spread} onChange={(event) => setDraft({ ...draft, spread: Number(event.target.value) })} /></label>
        </div>
        <div className="control-footer"><span>{dirty ? 'Draft changed · rerun to apply' : active ? 'Scenario active' : 'Baseline active'}</span><button className="primary" disabled={finished} onClick={() => setActive({ ...draft, weights: { ...draft.weights }, activation_index: index })}>Run comparison <span>↗</span></button></div>
      </section>

      <section className="forecast panel">
        <div className="panel-heading">
          <div>{checkpoints ? <span className="eyebrow">V5 · HISTORICAL REPLAY</span>
            : <ForecastContext retrieval={forecast.result?.retrieval} />}<h2>Final outcome</h2></div>
          {checkpoints && <div className="calibration-switch" role="group" aria-label="Path weighting">
            <button aria-pressed={raw} onClick={() => setRaw(true)}>Raw</button>
            <button aria-pressed={!raw} onClick={() => setRaw(false)}>Calibrated</button>
          </div>}
          <span className={`status ${forecast.status}`}><i />{forecast.status === 'ready' ? 'Simulated' : forecast.status === 'pending' ? 'Calculating' : forecast.status === 'finished' ? 'Final score' : 'Unavailable'}</span>
        </div>
        {forecast.status === 'failed' && <div className="inline-error">{forecast.error}</div>}
        <div className="metrics">
          <Metric label="HOME WIN" value={shown ? `${(shown.win_prob_home * 100).toFixed(1)}%` : '—'} baseline={scenario ? `${(baseline.win_prob_home * 100).toFixed(1)}%` : null} />
          <Metric label="HOME MARGIN" value={shown ? `${shown.margin_mean >= 0 ? '+' : ''}${shown.margin_mean.toFixed(1)}` : '—'} baseline={scenario ? `${baseline.margin_mean >= 0 ? '+' : ''}${baseline.margin_mean.toFixed(1)}` : null} />
          <Metric label="FINAL TOTAL" value={shown ? shown.total_mean.toFixed(1) : '—'} baseline={scenario ? baseline.total_mean.toFixed(1) : null} />
          <Metric label="COVER SPREAD" value={shown ? `${(shown.cover_prob_home * 100).toFixed(1)}%` : '—'} baseline={scenario ? `${(baseline.cover_prob_home * 100).toFixed(1)}%` : null} />
        </div>
        <div className="charts">
          <Histogram title="FINAL HOME MARGIN" baseline={baseline?.margin_histogram} scenario={scenario?.margin_histogram} interval={interval('margin')} />
          <Histogram title="FINAL TOTAL POINTS" baseline={baseline?.total_histogram} scenario={scenario?.total_histogram} interval={interval('total')} />
        </div>
        <div className="rates">
          <span className="rates-title" title="Share of sampled possessions for the adjusted offense. Event types can overlap.">
            {checkpoints && !raw ? 'WEIGHTED RATES' : 'ACHIEVED RATES'} <small>{scenario?.sampled_target_possessions != null ? `${scenario.sampled_target_possessions.toLocaleString()} possessions` : 'adjusted offense'}</small>
          </span>
          {WEIGHTS.map(([name, , resultLabel]) => <div key={name}><span>{resultLabel}</span><b>{scenario ? (name === 'pace' ? `${scenario.sampled_mean_duration.toFixed(1)}s` : `${((scenario.sampled_rates?.[name] || 0) * 100).toFixed(1)}%`) : '—'}</b></div>)}
        </div>
        <div className="forecast-footer"><span>{baseline ? `${baseline.runs} base${scenario ? ` + ${scenario.runs} trader` : ''} paths · ${forecast.elapsed_seconds?.toFixed(1) || '0.0'}s compute` : `${paths} paths / side · awaiting result`}</span><span>Model {data.model_version} · spread {active?.spread ?? -6.5}</span></div>
        {checkpoints && <div className="calibration-note">
          <span>Exploratory scenario · Reapply at each checkpoint.</span>
          {shown && Number.isInteger(active?.spread) && <span>Push {(100 * shown.push_prob_home).toFixed(1)}%</span>}
          {shown && <span>Effective paths {shown.path_ess.toFixed(0)} / {paths}</span>}
        </div>}
        {baseline?.min_effective_sample_size < 30 && <div className="inline-warning">Baseline effective sample size {baseline.min_effective_sample_size.toFixed(1)} in at least one state</div>}
        {scenario?.min_effective_sample_size < 30 && <div className="inline-warning">Trader effective sample size {scenario.min_effective_sample_size.toFixed(1)} in at least one state</div>}
      </section>
    </div>
  </main>
}

function Research() {
  const [question, setQuestion] = useState('')
  const [player, setPlayer] = useState('')
  const [kind, setKind] = useState(SOURCES[0])
  const [method, setMethod] = useState('semantic')
  const [results, setResults] = useState(null)
  const [answer, setAnswer] = useState('')
  const [document, setDocument] = useState(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  async function search() {
    setBusy('search'); setError(''); setAnswer(''); setDocument(null)
    try { setResults(await api('/api/research/search', { method: 'POST', body: JSON.stringify({ question, player, kind, method }) })) }
    catch (failure) { setError(failure.message); setResults(null) }
    finally { setBusy('') }
  }
  async function generate() {
    if (!results?.hits?.length) return
    setBusy('answer'); setError('')
    try { const body = await api('/api/research/answer', { method: 'POST', body: JSON.stringify({ question: results.question, hit_ids: results.hits.map((hit) => hit.id) }) }); setAnswer(body.answer) }
    catch (failure) { setError(failure.message) }
    finally { setBusy('') }
  }
  async function openDocument(hit) {
    setBusy('document'); setError('')
    try { setDocument(await api(`/api/research/document?id=${encodeURIComponent(hit.id)}`)) }
    catch (failure) { setError(failure.message) }
    finally { setBusy('') }
  }

  return <main className="research-view">
    <section className="research-query panel">
      <div className="panel-heading"><div><span className="eyebrow">RESEARCH / RAG</span><h2>Evidence search</h2></div><span className="tag">Retrospective</span></div>
      <label>QUESTION<textarea value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask about a player, team, injury or report…" /></label>
      <div className="field-grid"><label>PLAYER <span className="tiny">OPTIONAL</span><input value={player} onChange={(event) => setPlayer(event.target.value)} placeholder="Name" /></label><label>SOURCE TYPE<select value={kind} onChange={(event) => setKind(event.target.value)}>{SOURCES.map((source) => <option key={source}>{source}</option>)}</select></label></div>
      <div className="method-switch"><button className={method === 'semantic' ? 'selected' : ''} onClick={() => setMethod('semantic')}>Semantic</button><button className={method === 'keyword' ? 'selected' : ''} onClick={() => setMethod('keyword')}>Keyword</button></div>
      <button className="primary full" onClick={search} disabled={!question.trim() || !!busy}>{busy === 'search' ? 'Searching…' : 'Search evidence'}</button>
      <p className="research-note">Search is local. Generating a cited answer is a separate action that uses OpenAI API credits. Documents may postdate the replay game.</p>
      {results && <div className="search-count">{results.hits.length} source documents found · {results.method} search</div>}
      {error && <div className="inline-error">{error}</div>}
    </section>
    <section className="research-results panel">
      <div className="panel-heading"><div><span className="eyebrow">SOURCES</span><h2>Retrieved evidence</h2></div>{results?.hits?.length > 0 && <button className="secondary" onClick={generate} disabled={!!busy}>{busy === 'answer' ? 'Generating…' : 'Generate cited answer'}</button>}</div>
      {answer && <div className="answer"><span className="eyebrow">CITED ANSWER</span><p>{answer}</p></div>}
      <div className="evidence-list">{results?.hits?.length ? results.hits.map((hit, index) => <article key={hit.id} className="evidence"><div><span className="reference">[{index + 1}]</span><strong>{hit.title}</strong></div><small>{hit.source} · {String(hit.published_at_utc || '').slice(0, 10)} · {hit.document_type}</small><p>{hit.text}</p><div className="evidence-actions">{hit.url && <a href={hit.url} target="_blank" rel="noreferrer">Open source ↗</a>}<button onClick={() => openDocument(hit)}>Read full document</button></div></article>) : <div className="empty-state">Search the local research corpus to inspect cited source passages.</div>}</div>
    </section>
    {document && <div className="modal-backdrop" onClick={() => setDocument(null)}><section className="document-modal" onClick={(event) => event.stopPropagation()}><div className="panel-heading"><h2>{document.title || 'Original document'}</h2><button className="secondary" onClick={() => setDocument(null)}>Close</button></div><pre>{document.body_text}</pre></section></div>}
  </main>
}

export default function App() {
  const [view, setView] = useState('desk')
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => { api('/api/game').then(setData).catch((failure) => setError(failure.message)) }, [])
  return <div className="app-shell">
    <header className="topbar"><div className="brand"><span className="brand-mark">◎</span><div><strong>TRADER CONSOLE</strong><small>NBA SCENARIO MONITOR</small></div></div><nav aria-label="Main views"><button className={view === 'desk' ? 'active' : ''} onClick={() => setView('desk')}>Trader Console</button><button className={view === 'research' ? 'active' : ''} onClick={() => setView('research')}>Intelligence Hub</button></nav><div className="top-status"><i className={data?.service_connected ? 'connected' : ''} />{data?.checkpoint_mode ? 'V5 · RESEARCH' : data?.model_version === 'context_knn_v2' ? 'LOCAL KNN' : data?.service_connected ? 'EMR BRIDGE SET' : 'SERVICE OFFLINE'}</div></header>
    {error ? <div className="load-error">{error}</div> : !data ? <div className="load-state">Loading accepted game replay…</div> : view === 'desk' ? <GameDesk data={data} /> : <Research />}
  </div>
}
