"""Single-game monitoring and what-if simulation. Run with streamlit run."""

from bisect import bisect_right
import json
import math
import os
from pathlib import Path
import time

import streamlit as st

try:
    from scripts.warehouse.game_simulation import MODEL_VERSION, SampleModel, replay_states, simulate_remaining
    from scripts.warehouse.prepare_game_monitor import load_snapshot
except ModuleNotFoundError:
    from game_simulation import MODEL_VERSION, SampleModel, replay_states, simulate_remaining
    from prepare_game_monitor import load_snapshot


PAGES = ("Game Monitoring", "What-if Simulator", "Research & Review")
WEIGHT_LABELS = (("3pt", "3PT frequency"), ("2pt", "2PT frequency"),
                 ("turnover", "Turnover rate"), ("pace", "Pace"),
                 ("ft", "FT frequency"))


@st.cache_resource(show_spinner="Loading prepared game snapshot...")
def dashboard_data(cache_dir):
    directory = Path(cache_dir)
    game, replay, samples = load_snapshot(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    baselines = json.loads((directory / "baselines.json").read_text(encoding="utf-8"))
    if (manifest.get("model_version") != MODEL_VERSION
            or not manifest.get("baseline_runs")
            or len(baselines) != len(replay)
            or any(row.get("state_index") != index
                   or row.get("runs") != manifest["baseline_runs"]
                   or row.get("model_version") != MODEL_VERSION
                   for index, row in enumerate(baselines))):
        raise ValueError("Baseline cache is incomplete or belongs to a different model snapshot")
    return game, replay, replay_states(game, replay), baselines, SampleModel(samples)


def clock_text(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def _advance_playback(state, elapsed, states):
    """Advance to the latest confirmed start released by the SimPy feed."""
    timeline = [row["feed_elapsed"] for row in states]
    state["playback_elapsed"] = min(max(0, elapsed), timeline[-1])
    state["replay_index"] = bisect_right(timeline, state["playback_elapsed"]) - 1
    if state["replay_index"] == len(states) - 1:
        state["playing"] = False


def set_playback(state, enabled, now, states):
    """Pause or resume without counting time spent paused."""
    if enabled and state["replay_index"] < len(states) - 1:
        state["playing"] = True
        state["playback_anchor_wall"] = now
        state["playback_anchor_elapsed"] = state.get(
            "playback_elapsed", states[state["replay_index"]]["feed_elapsed"])
    else:
        if "playback_anchor_wall" in state:
            elapsed = state["playback_anchor_elapsed"] + max(0, now - state["playback_anchor_wall"])
            _advance_playback(state, elapsed, states)
        state["playing"] = False


def tick_playback(state, now, states):
    """Release recorded possessions at 1× SimPy game-clock time."""
    if not state.get("playing") or state["replay_index"] >= len(states) - 1:
        return False
    previous_second = int(state.get("playback_elapsed", 0))
    previous_index = state["replay_index"]
    elapsed = state["playback_anchor_elapsed"] + max(0, now - state["playback_anchor_wall"])
    _advance_playback(state, elapsed, states)
    return int(state["playback_elapsed"]) != previous_second or state["replay_index"] != previous_index


def state_header(game, state, clock=None):
    period = state["period"]
    clock = state["clock"] if clock is None else clock
    st.caption(f"{game['game_date']} · {'Q' if period <= 4 else 'OT'}{period if period <= 4 else period - 4} · "
               f"{clock_text(clock)} remaining · Game ID {game['game_id']}")
    away_col, middle, home_col = st.columns((2, 1, 2))
    away_col.metric(game["away_name"], state["away_score"])
    middle.markdown("<h2 style='text-align:center'>@</h2>", unsafe_allow_html=True)
    home_col.metric(game["home_name"], state["home_score"])


def render_monitor(game, replay, states, baselines):
    st.title("Game Monitoring")
    st.caption("Recorded game replay · SimPy mock API feed · One verified warehouse game")
    index = st.session_state["replay_index"]
    state = states[index]
    elapsed = st.session_state.get("playback_elapsed", state["feed_elapsed"])
    clock = max(0, math.ceil(state["clock"] - (elapsed - state["feed_elapsed"])))
    state_header(game, state, clock=clock)
    if index < len(replay):
        offense = game["home_name"] if state["offense_team_id"] == game["home_team_id"] else game["away_name"]
        label = "Current possession" if elapsed > state["feed_elapsed"] else "Next confirmed possession"
        st.info(f"{label}: {offense} · {state['start_type'].replace('_', ' ')}")
        if elapsed > state["feed_elapsed"]:
            st.caption("Possession in progress; the baseline remains anchored at its confirmed start "
                       "until the next record arrives.")
    else:
        st.success("Final recorded score · Replay complete")
    cols = st.columns(4)
    def jump_to(target):
        st.session_state.update(replay_index=target, playback_elapsed=states[target]["feed_elapsed"],
                                playing=False)

    cols[0].button("Back", key="previous_possession", disabled=index == 0,
                   on_click=lambda: jump_to(index - 1))
    cols[1].button("Next possession", key="next_possession", disabled=index >= len(replay),
                   on_click=lambda: jump_to(index + 1))
    cols[2].button("Restart", key="restart_replay",
                   disabled=index == 0 and elapsed <= states[0]["feed_elapsed"],
                   on_click=lambda: jump_to(0))
    cols[3].toggle("Auto-play · 1×", key="playing", disabled=index >= len(replay),
                   on_change=lambda: set_playback(st.session_state, st.session_state["playing"],
                                                  time.monotonic(), states))
    st.caption("1× recorded game clock: a possession arrives after its actual game-clock duration. "
               "Timeouts and period breaks are excluded.")

    @st.fragment(run_every="1s")
    def auto_advance():
        if tick_playback(st.session_state, time.monotonic(), states):
            st.rerun()

    auto_advance()
    st.progress(min(1.0, elapsed / states[-1]["feed_elapsed"]),
                text=f"{clock_text(elapsed)} of {clock_text(states[-1]['feed_elapsed'])} game-clock time · "
                     f"{index} of {len(replay)} possessions received")
    if index > 0:
        last = replay[index - 1]
        st.caption(f"Last received: Q{last['period_no']} {clock_text(last['start_seconds_remaining'])} · "
                   f"{last['end_type'].replace('_', ' ')} · {last['offense_points']} points · "
                   f"{last['duration_seconds']} game-clock seconds")
    st.line_chart({game["away_name"]: [row["away_score"] for row in states[:index + 1]],
                   game["home_name"]: [row["home_score"] for row in states[:index + 1]]},
                  height=220)
    if index < len(replay):
        baseline = baselines[index]
        st.subheader("Experimental baseline from this start")
        a, b, c = st.columns(3)
        a.metric(f"{game['home_name']} win", f"{baseline['win_prob_home']:.1%}")
        b.metric("Expected final margin · home", f"{baseline['margin_mean']:+.1f}")
        c.metric("Expected final total", f"{baseline['total_mean']:.1f}")
        st.caption(f"{baseline['runs']} simulated paths · {baseline['model_version']} · Pregame historical "
                   "games weighted by recency and shared teams · Model not yet calibrated")
        for warning in baseline.get("warnings", []):
            st.warning(warning)
        st.button("Open What-if Simulator", key="open_simulator", type="primary",
                  on_click=lambda: st.session_state.update(page="What-if Simulator",
                                                           playing=False,
                                                           playback_elapsed=states[index]["feed_elapsed"]))


def _result_column(column, title, result, game):
    with column:
        st.markdown(f"#### {title}")
        st.metric(f"{game['home_name']} win", f"{result['win_prob_home']:.1%}")
        st.metric("Final home margin · mean", f"{result['margin_mean']:+.1f}")
        st.metric("Final total · mean", f"{result['total_mean']:.1f}")
        st.metric("Home covers hypothetical spread", f"{result['cover_prob_home']:.1%}")
        st.caption(f"Margin 10–90%: {result['margin_p10']:+} to {result['margin_p90']:+} · "
                   f"Total 10–90%: {result['total_p10']} to {result['total_p90']}")


def _histogram_rows(baseline, adjusted, field, label):
    bins = sorted({int(key) for key in baseline[field]} | {int(key) for key in adjusted[field]})
    return [{label: bucket, "Baseline": baseline[field].get(bucket, 0),
             "Adjusted": adjusted[field].get(bucket, 0)} for bucket in bins]


def render_simulator(game, replay, states, baselines, model):
    st.title("What-if Simulator")
    st.caption("Experimental conditional sampling · Pregame games weighted by recency and shared teams · "
               "Trader assumptions are relative weights, not causal effects")
    index = st.session_state["replay_index"]
    state = states[index]
    state_header(game, state)
    if index >= len(replay):
        st.warning("The game has ended. Step back to a confirmed possession start to simulate.")
        return
    st.caption(f"Starting at confirmed possession {index + 1} of {len(replay)} · "
               "Observed future scores are hidden from these forecasts")
    scenario = st.session_state.setdefault("scenario", {})
    team_names = {game["home_team_id"]: game["home_name"],
                  game["away_team_id"]: game["away_name"]}
    team_ids = list(team_names)
    team = st.selectbox("Affected offense", team_ids,
                        index=team_ids.index(scenario.get("team", team_ids[0])),
                        format_func=lambda value: team_names[value])
    horizon = st.selectbox("Adjustment effective for", ("Rest of game", "Next 5 team possessions",
                                                        "Next 10 team possessions"),
                           index=("Rest of game", "Next 5 team possessions",
                                  "Next 10 team possessions").index(scenario.get("horizon", "Rest of game")))
    weight_columns = st.columns(2)
    weights = {}
    for offset, (name, label) in enumerate(WEIGHT_LABELS):
        weights[name] = weight_columns[offset % 2].slider(
            label, min_value=0.25 if name == "pace" else 0.0,
            max_value=3.0, step=0.25,
            value=float(scenario.get("weights", {}).get(name, 1.0)), key=f"weight_{name}")
    st.caption("1.0 = historical weight · 0 = exclude matching event samples · 3.0 = triple their relative weight. "
               "Pace >1 favors shorter game-clock possessions; pace remains positive. Labels can overlap.")
    reason = st.text_input("Trader reason", value=scenario.get("reason", "Demo hypothesis"))
    spread = st.number_input("Hypothetical home spread", value=float(scenario.get("spread", -6.5)),
                             step=0.5, help="No historical market spread is available for this replay.")
    runs = st.number_input("Simulated paths per side", min_value=100, max_value=5000,
                           value=int(scenario.get("runs", 1000)), step=100)
    st.session_state["scenario"] = dict(team=team, horizon=horizon, weights=weights,
                                        reason=reason, spread=spread, runs=runs)
    if st.button("Run comparison", key="run_comparison", type="primary"):
        active = None if horizon == "Rest of game" else int(horizon.split()[1])
        start = {**state, "home_team_id": game["home_team_id"],
                 "away_team_id": game["away_team_id"]}
        seed = 100000 + index
        with st.spinner("Simulating remaining possessions..."):
            try:
                baseline = simulate_remaining(start, model, {}, team, seed, runs, spread)
                adjusted = simulate_remaining(start, model, weights, team, seed, runs,
                                              spread, active_possessions=active)
            except ValueError as error:
                st.error(str(error))
            else:
                st.session_state["comparison"] = dict(state_index=index, baseline=baseline,
                                                       adjusted=adjusted, team=team,
                                                       weights=weights, reason=reason,
                                                       horizon=horizon, spread=spread,
                                                       runs=runs)
    result = st.session_state.get("comparison")
    current_settings = st.session_state["scenario"]
    current = result and result["state_index"] == index and all(
        result.get(key) == current_settings[key]
        for key in ("team", "weights", "reason", "horizon", "spread", "runs"))
    if current:
        st.subheader("Baseline vs trader scenario")
        left, right = st.columns(2)
        _result_column(left, "Baseline", result["baseline"], game)
        _result_column(right, "Adjusted", result["adjusted"], game)
        for warning in result["adjusted"]["warnings"]:
            st.warning(warning)
        st.subheader("Final margin distribution")
        st.bar_chart(_histogram_rows(result["baseline"], result["adjusted"],
                                     "margin_histogram", "Home margin"),
                     x="Home margin", y=["Baseline", "Adjusted"], height=220)
        st.subheader("Final total distribution")
        st.bar_chart(_histogram_rows(result["baseline"], result["adjusted"],
                                     "total_histogram", "Total points"),
                     x="Total points", y=["Baseline", "Adjusted"], height=220)
        st.caption("Each bar counts simulated final outcomes in a five-point bin.")
        st.caption(f"Same start, model, {result['baseline']['runs']} paths, and seed "
                   f"{result['baseline']['seed']} · Home spread {result['spread']:+} is hypothetical")
        st.markdown("#### Achieved rates for affected offense")
        columns = st.columns(5)
        for offset, (name, label) in enumerate(WEIGHT_LABELS):
            value = result["adjusted"]["sampled_mean_duration"] if name == "pace" else result["adjusted"]["sampled_rates"][name]
            columns[offset].metric(label, f"{value:.1f} s" if name == "pace" else f"{value:.1%}")
        st.caption(f"Denominator: {result['adjusted']['sampled_possessions']:,} sampled possessions "
                   f"for {team_names[result['team']]} across all paths. Duration uses game-clock seconds.")
        st.download_button("Download scenario JSON", data=json.dumps({
            "game_id": game["game_id"], "game_date": game["game_date"],
            "state": state, "scenario": {key: result[key] for key in
                                          ("team", "weights", "reason", "horizon", "spread", "runs")},
            "baseline": result["baseline"], "adjusted": result["adjusted"]},
            indent=2), file_name=f"game-{game['game_id']}-possession-{index + 1}-scenario.json",
            mime="application/json")
    st.button("Back to Game Monitoring", key="back_to_monitor",
              on_click=lambda: st.session_state.update(page="Game Monitoring"))


def main():
    st.set_page_config(page_title="NBA Game Monitor", page_icon="🏀", layout="wide")
    cache_dir = os.environ.get("GAME_MONITOR_CACHE", ".local/game-monitor")
    try:
        game, replay, states, baselines, model = dashboard_data(cache_dir)
    except (FileNotFoundError, ValueError, OSError) as error:
        st.error(f"Game snapshot unavailable: {error}")
        st.code("python scripts/warehouse/prepare_game_monitor.py --aws-profile YOUR_PROFILE")
        return
    st.session_state.setdefault("replay_index", 0)
    st.session_state["replay_index"] = min(st.session_state["replay_index"], len(replay))
    st.session_state.setdefault("playback_elapsed", states[st.session_state["replay_index"]]["feed_elapsed"])
    st.session_state.setdefault("page", PAGES[0])
    page = st.sidebar.radio("Dashboard", PAGES, key="page")
    st.sidebar.caption(f"Verified S3 warehouse · {game['game_id']} · {len(replay)} possessions")
    if page == PAGES[0]:
        render_monitor(game, replay, states, baselines)
    elif page == PAGES[1]:
        render_simulator(game, replay, states, baselines, model)
    else:
        st.warning("Retrospective research: current search may include documents published after this game.")
        from scripts.RAG import research_dashboard
        research_dashboard.main(embedded=True)


if __name__ == "__main__":
    main()
