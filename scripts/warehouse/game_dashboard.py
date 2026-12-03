"""Single-game monitoring and what-if simulation. Run with streamlit run."""

from bisect import bisect_right
import json
import math
import os
from pathlib import Path
import time
from copy import deepcopy

import streamlit as st

try:
    from scripts.warehouse.game_simulation import MODEL_VERSION, SampleModel, replay_states, simulate_remaining
    from scripts.warehouse.prepare_game_monitor import load_replay_snapshot, load_snapshot
    from scripts.warehouse.emr_monitor_client import get_forecast, post_forecast, update_forecast
except ModuleNotFoundError:
    from game_simulation import MODEL_VERSION, SampleModel, replay_states, simulate_remaining
    from prepare_game_monitor import load_replay_snapshot, load_snapshot
    from emr_monitor_client import get_forecast, post_forecast, update_forecast


PAGES = ("Game Monitoring", "What-if Simulator", "Research & Review")
WEIGHT_LABELS = (("3pt", "3PT frequency"), ("2pt", "2PT frequency"),
                 ("turnover", "Turnover rate"), ("pace", "Pace"),
                 ("ft", "FT frequency"))
EMR_MODEL_VERSION = "emr_conditional_v1"


@st.cache_resource(show_spinner="Loading prepared game snapshot...")
def dashboard_data(cache_dir, remote_mode=False, preview_mode=False):
    directory = Path(cache_dir)
    if preview_mode:
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        game = json.loads((directory / "game.json").read_text(encoding="utf-8"))
        replay = json.loads((directory / "replay.json").read_text(encoding="utf-8"))
        if (manifest.get("audit_status") != "accepted"
                or manifest.get("game_id") != game.get("game_id")
                or manifest.get("replay_possessions") != len(replay)):
            raise ValueError("Incomplete preview replay cache")
        return game, replay, replay_states(game, replay), None, None
    if remote_mode:
        game, replay = load_replay_snapshot(directory)
        return game, replay, replay_states(game, replay), None, None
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


def build_forecast_request(game, state, active_scenario, model_version, replay=None):
    """Pin a forecast to one confirmed start and submitted Trader settings."""
    start = {key: state[key] for key in ("index", "period", "clock", "home_score",
                                         "away_score", "offense_team_id", "start_type")}
    start.update(home_team_id=int(game["home_team_id"]),
                 away_team_id=int(game["away_team_id"]))
    request = dict(game_id=game["game_id"], model_version=model_version,
                   state_index=int(state["index"]), state=start,
                   team_id=int(game["home_team_id"]), seed=100000 + int(state["index"]),
                   spread=-6.5)
    if active_scenario is not None:
        activation = int(active_scenario.get("activation_index", state["index"]))
        if int(state["index"]) >= activation:
            horizon = active_scenario["horizon"]
            remaining = None
            if horizon != "Rest of game":
                remaining = int(horizon.split()[1])
                if replay is not None:
                    observed = sum(int(row["offense_team_id"]) == int(active_scenario["team"])
                                   for row in replay[activation:int(state["index"])])
                    remaining = max(0, remaining - observed)
            if remaining is None or remaining > 0:
                request.update(team_id=int(active_scenario["team"]),
                               weights=active_scenario["weights"],
                               spread=float(active_scenario["spread"]))
                if remaining is not None:
                    request["active_possessions"] = remaining
    return request


def preview_forecast(cache_dir, index, scenario_active):
    """Show labeled sample curves from the existing cache without computing."""
    baselines = json.loads((Path(cache_dir) / "baselines.json").read_text(encoding="utf-8"))
    baseline = deepcopy(baselines[index])
    result = {"baseline": baseline, "seed": baseline.get("seed", 0)}
    if scenario_active:
        adjusted = deepcopy(baseline)
        adjusted["sampled_target_possessions"] = baseline.get("sampled_possessions", 0)
        for field in ("margin_histogram", "total_histogram"):
            adjusted[field] = {int(bucket) + 5: count
                               for bucket, count in adjusted[field].items()}
        adjusted["margin_mean"] += 5
        adjusted["total_mean"] += 5
        adjusted["margin_p10"] += 5
        adjusted["margin_p90"] += 5
        adjusted["total_p10"] += 5
        adjusted["total_p90"] += 5
        result["scenario"] = adjusted
    return dict(status="ready", model_version="UI preview · sample curves",
                elapsed_seconds=0, result=result)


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


def render_remote_controls(game, state):
    """Keep Trader adjustments beside the live forecast on one screen."""
    st.subheader("Trader scenario")
    current = st.session_state.get("scenario", {})
    team_names = {int(game["home_team_id"]): game["home_name"],
                  int(game["away_team_id"]): game["away_name"]}
    team_ids = list(team_names)
    selected_team = current.get("team", team_ids[0])
    if selected_team not in team_ids:
        selected_team = team_ids[0]
    team = st.selectbox("Affected offense", team_ids,
                        index=team_ids.index(selected_team),
                        format_func=lambda value: team_names[value])
    horizons = ("Rest of game", "Next 5 team possessions",
                "Next 10 team possessions")
    horizon = st.selectbox("Adjustment effective for", horizons,
                           index=horizons.index(current.get("horizon", horizons[0])))
    weights = {}
    for name, label in WEIGHT_LABELS:
        weights[name] = st.slider(label, min_value=0.25 if name == "pace" else 0.0,
                                  max_value=3.0, step=0.25,
                                  value=float(current.get("weights", {}).get(name, 1.0)),
                                  key=f"weight_{name}")
    reason = st.text_input("Trader reason", value=current.get("reason", "Demo hypothesis"))
    spread = st.number_input("Hypothetical home spread",
                             value=float(current.get("spread", -6.5)), step=0.5)
    st.caption("Weights change relative sampling likelihood. This spread is hypothetical.")
    st.session_state["scenario"] = dict(team=team, horizon=horizon, weights=weights,
                                        reason=reason, spread=spread)
    if st.button("Run comparison", key="run_comparison", type="primary"):
        st.session_state["active_scenario"] = {
            **st.session_state["scenario"], "activation_index": state["index"]}
    active = st.session_state.get("active_scenario")
    if active and any(active.get(key) != st.session_state["scenario"][key]
                      for key in ("team", "horizon", "weights", "reason", "spread")):
        st.info("Controls have changed. Run comparison to apply them.")


@st.fragment(run_every="1s")
def render_remote_forecast(game, state, replay):
    """Poll only the forecast owned by the displayed confirmed start."""
    scenario = st.session_state.get("active_scenario")
    request = build_forecast_request(game, state, scenario, EMR_MODEL_VERSION, replay)
    if scenario is not None and "weights" not in request:
        if state["index"] < scenario.get("activation_index", 0):
            st.caption("Trader adjustment starts at a later possession; showing baseline only.")
        else:
            st.caption("Trader adjustment has expired; showing baseline only.")
    if os.environ.get("GAME_MONITOR_PREVIEW") == "1":
        st.warning("UI PREVIEW: sample curves only. Trader controls do not run a simulation.")
        forecast = preview_forecast(os.environ.get("GAME_MONITOR_CACHE", ".local/game-monitor"),
                                    state["index"], "weights" in request)
    else:
        url = os.environ.get("GAME_MONITOR_SERVICE_URL", "")
        token = os.environ.get("GAME_MONITOR_API_TOKEN", "")
        forecast = update_forecast(
            st.session_state, request,
            lambda payload: post_forecast(url, token, payload),
            lambda: get_forecast(url, token))
    if forecast["status"] == "pending":
        st.info(f"Simulating from confirmed possession {state['index'] + 1}...")
        if forecast.get("error"):
            st.caption(forecast["error"])
        return
    if forecast["status"] != "ready":
        st.error(f"Forecast unavailable for possession {state['index'] + 1}: "
                 f"{forecast.get('error') or forecast['status']}")
        return
    result = forecast["result"]
    baseline = result["baseline"]
    adjusted = result.get("scenario") if "weights" in request else None
    st.subheader("Final outcome distributions from this possession")
    if adjusted:
        left, right = st.columns(2)
        _result_column(left, "Baseline", baseline, game)
        _result_column(right, "Trader scenario", adjusted, game)
    else:
        a, b, c = st.columns(3)
        a.metric(f"{game['home_name']} win", f"{baseline['win_prob_home']:.1%}")
        b.metric("Expected final margin · home", f"{baseline['margin_mean']:+.1f}")
        c.metric("Expected final total", f"{baseline['total_mean']:.1f}")
    for field, label in (("margin_histogram", "Final home margin"),
                         ("total_histogram", "Final total points")):
        st.markdown(f"#### {label}")
        if adjusted:
            data = _histogram_rows(baseline, adjusted, field, label)
            st.line_chart(data, x=label, y=["Baseline", "Adjusted"], height=230)
        else:
            counts = {int(key): count for key, count in baseline[field].items()}
            data = [{label: bucket, "Baseline": count}
                    for bucket, count in sorted(counts.items())]
            st.line_chart(data, x=label, y="Baseline", height=230)
    for title, summary in (("Baseline", baseline), ("Trader scenario", adjusted)):
        if summary and summary.get("min_effective_sample_size", 30) < 30:
            st.warning(f"{title}: low effective historical sample size "
                       f"({summary['min_effective_sample_size']:.1f}) in at least one state")
    if adjusted and "sampled_rates" in adjusted:
        st.markdown("#### Achieved rates for adjusted offense")
        columns = st.columns(5)
        for offset, (name, label) in enumerate(WEIGHT_LABELS):
            value = (adjusted["sampled_mean_duration"] if name == "pace"
                     else adjusted["sampled_rates"][name])
            columns[offset].metric(label, f"{value:.1f} s" if name == "pace"
                                   else f"{value:.1%}")
        st.caption(f"Denominator: {adjusted['sampled_target_possessions']:,} "
                   "sampled possessions for the affected offense across all paths.")
    path_label = f"{baseline['runs']:,} baseline paths"
    if adjusted:
        path_label += f" + {adjusted['runs']:,} scenario paths"
    st.caption(f"Confirmed possession {state['index'] + 1} · {path_label} · "
               f"{forecast['model_version']} · seed {result['seed']} · "
               f"{forecast.get('elapsed_seconds', 0):.2f}s · hypothetical spread "
               f"{request['spread']:+}")


def render_monitor(game, replay, states, baselines):
    if baselines is None:
        st.title("Game Monitoring + What-if Simulator")
        mode_label = ("UI preview with sample curves" if os.environ.get("GAME_MONITOR_PREVIEW") == "1"
                      else "EMR forecast per confirmed start")
        st.caption(f"Recorded game replay · SimPy mock API feed · {mode_label}")
    else:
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
    if index < len(replay) and baselines is None:
        left, right = st.columns((1, 2), gap="large")
        with left:
            render_remote_controls(game, state)
        with right:
            render_remote_forecast(game, state, replay)
    if index < len(replay) and baselines is not None:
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
    baseline_counts = {int(key): value for key, value in baseline[field].items()}
    adjusted_counts = {int(key): value for key, value in adjusted[field].items()}
    bins = sorted(set(baseline_counts) | set(adjusted_counts))
    return [{label: bucket, "Baseline": baseline_counts.get(bucket, 0),
             "Adjusted": adjusted_counts.get(bucket, 0)} for bucket in bins]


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
    preview_mode = os.environ.get("GAME_MONITOR_PREVIEW") == "1"
    remote_mode = preview_mode or bool(os.environ.get("GAME_MONITOR_SERVICE_URL"))
    default_cache = ".local/game-monitor" if preview_mode else (
        ".local/emr-monitor-replay" if remote_mode else ".local/game-monitor")
    cache_dir = os.environ.get("GAME_MONITOR_CACHE", default_cache)
    try:
        game, replay, states, baselines, model = dashboard_data(cache_dir, remote_mode,
                                                               preview_mode)
    except (FileNotFoundError, ValueError, OSError) as error:
        st.error(f"Game snapshot unavailable: {error}")
        if remote_mode:
            st.code("python scripts/warehouse/prepare_game_monitor.py --replay-only "
                    "--destination .local/emr-monitor-replay")
        else:
            st.code("python scripts/warehouse/prepare_game_monitor.py --aws-profile YOUR_PROFILE")
        return
    st.session_state.setdefault("replay_index", 0)
    st.session_state["replay_index"] = min(st.session_state["replay_index"], len(replay))
    st.session_state.setdefault("playback_elapsed", states[st.session_state["replay_index"]]["feed_elapsed"])
    pages = ("Game Monitoring + Simulator", "Research & Review") if remote_mode else PAGES
    if st.session_state.get("page") not in pages:
        st.session_state["page"] = pages[0]
    page = st.sidebar.radio("Dashboard", pages, key="page")
    st.sidebar.caption(f"Verified S3 warehouse · {game['game_id']} · {len(replay)} possessions")
    if page == pages[0]:
        render_monitor(game, replay, states, baselines)
    elif page == PAGES[1]:
        render_simulator(game, replay, states, baselines, model)
    else:
        st.warning("Retrospective research: current search may include documents published after this game.")
        from scripts.RAG import research_dashboard
        research_dashboard.main(embedded=True)


if __name__ == "__main__":
    main()
