import mysql.connector
import streamlit as st

st.title("What-if Simulator")

# Load saved checkpoints with the game state at the start of each possession.
query = """
    SELECT c.session_id, c.checkpoint_id, s.game_id, c.rule_version, c.period_no,
           c.start_event, p.start_seconds_remaining,
           p.is_home_offense, p.offense_team_id, p.start_margin_offense
    FROM trader_ops.session_checkpoint AS c
    JOIN trader_ops.replay_session AS s
        ON s.session_id = c.session_id
    JOIN nba_sim_dw.fact_possession AS p
        ON p.game_id = s.game_id
       AND p.rule_version = c.rule_version
       AND p.period_no = c.period_no
       AND p.start_event = c.start_event
    ORDER BY c.checkpoint_id DESC
"""

def connect(password):
    return mysql.connector.connect(
        host="draftkings-raw.cm1q8c8emi2g.us-east-1.rds.amazonaws.com",
        port=3306,
        user="admin",
        password=password,
        connection_timeout=10,
    )


with st.form("connection"):
    password = st.text_input("MySQL password", type="password")
    load = st.form_submit_button("Load checkpoints")

if load:
    st.session_state.pop("pace_result", None)
    st.session_state.pop("sim_checkpoints", None)
    try:
        with connect(password) as db:
            with db.cursor(dictionary=True) as cursor:
                cursor.execute(query)
                st.session_state.sim_checkpoints = cursor.fetchall()
    except mysql.connector.Error as error:
        st.error(f"Could not load checkpoints (MySQL error {error.errno}).")

# Let the user choose a checkpoint and inspect its starting state.
rows = st.session_state.get("sim_checkpoints")
if rows is None:
    st.stop()
if not rows:
    st.info("Save a checkpoint in Game Monitor first.")
    st.stop()

states = {row["checkpoint_id"]: row for row in rows}
selected = st.selectbox(
    "Starting checkpoint",
    options=list(states),
    format_func=lambda key: f"Session {states[key]['session_id']} · Checkpoint {key}",
)
state = states[selected]
minutes, seconds = divmod(int(state["start_seconds_remaining"]), 60)

st.caption(f"Game {state['game_id']} · Start event {state['start_event']}")
clock, offense, margin = st.columns(3)
clock.metric("Period and clock", f"Q{state['period_no']} · {minutes}:{seconds:02d}")
offense.metric("On offense", "Home" if state["is_home_offense"] else "Away")
margin.metric("Offense margin", f"{state['start_margin_offense']:+d}")


def show_pace_comparison():
    st.subheader("What if the offense plays faster?")
    st.caption("One possession · Applies to the team on offense at this checkpoint.")
    weight = st.slider("Relative weight for shorter possessions", 1.0, 3.0, 1.5, 0.25)
    selection = (selected, weight)
    if st.session_state.get("pace_result", {}).get("selection") != selection:
        st.session_state.pop("pace_result", None)
    if st.button("Compare pace"):
        st.session_state.pop("pace_result", None)
        history_query = """
            SELECT period_no, start_event, start_seconds_remaining,
                   is_home_offense, start_margin_offense
            FROM nba_sim_dw.fact_possession
            WHERE game_id = %s AND rule_version = %s
              AND (period_no < %s OR (period_no = %s AND start_event <= %s))
            ORDER BY period_no, start_event
        """
        period = state["period_no"]
        params = (state["game_id"], state["rule_version"], period, period, state["start_event"])
        try:
            with connect(password) as db:
                with db.cursor(dictionary=True) as cursor:
                    cursor.execute(history_query, params)
                    history = cursor.fetchall()
        except mysql.connector.Error as error:
            st.error(f"Could not load possession history (MySQL error {error.errno}).")
            return

        samples = []
        for start, end in zip(history, history[1:]):
            if start["period_no"] != end["period_no"] or start["is_home_offense"] != state["is_home_offense"]:
                continue
            fields = ("start_seconds_remaining", "start_margin_offense", "is_home_offense")
            if any(row[field] is None for row in (start, end) for field in fields):
                continue
            elapsed = int(start["start_seconds_remaining"] - end["start_seconds_remaining"])
            if elapsed < 0:
                continue
            end_margin = int(end["start_margin_offense"])
            if end["is_home_offense"] != start["is_home_offense"]:
                end_margin = -end_margin
            samples.append((elapsed, end_margin - int(start["start_margin_offense"])))

        if len(samples) < 2:
            st.info("Fewer than two earlier possessions qualify. Try a later checkpoint.")
            return

        from statistics import median

        cutoff = median(seconds for seconds, change in samples)
        weights = [weight if seconds < cutoff else 1.0 for seconds, change in samples]
        rows = []
        for label, values in [
            ("Expected possession length (seconds)", [seconds for seconds, change in samples]),
            ("Expected offense margin after possession (points)",
             [int(state["start_margin_offense"]) + change for seconds, change in samples]),
        ]:
            baseline = sum(values) / len(values)
            scenario = sum(value * w for value, w in zip(values, weights)) / sum(weights)
            rows.append({"Metric": label, "Baseline": round(baseline, 2),
                         "Scenario": round(scenario, 2), "Change": round(scenario - baseline, 2)})
        st.session_state.pace_result = {
            "selection": selection, "rows": rows, "count": len(samples), "cutoff": cutoff
        }

    result = st.session_state.get("pace_result")
    if result:
        count, cutoff = result["count"], result["cutoff"]
        st.caption(f"{count} earlier possessions by this offense. Possessions shorter than "
                   f"{cutoff:g} seconds receive a weight of {weight:.2f}. All others receive 1.00.")
        st.table(result["rows"])
        team_id = state.get("offense_team_id")
        if team_id is None:
            st.info("Reload checkpoints to look up the offense team ID. A team ID is required to save.")
        elif "scenario_id" in result:
            st.success(f"Saved scenario {result['scenario_id']} (version 1).")
        elif st.button("Save scenario"):
            name = f"Pace {weight:.2f} at checkpoint {selected}"
            duration, margin = result["rows"]
            note = (f"Single-possession pace comparison at checkpoint {selected}. "
                    f"{count} earlier possessions, short-possession cutoff {cutoff:g} seconds. "
                    f"Expected seconds (baseline / adjusted): {duration['Baseline']} / {duration['Scenario']}. "
                    f"Expected offense margin (baseline / adjusted): {margin['Baseline']} / {margin['Scenario']}.")
            try:
                with connect(password) as db:
                    with db.cursor() as cursor:
                        cursor.execute(
                            "INSERT INTO trader_ops.scenario "
                            "(session_id, target_team_id, scenario_name) VALUES (%s, %s, %s)",
                            (state["session_id"], team_id, name),
                        )
                        scenario_id = cursor.lastrowid
                        cursor.execute(
                            "INSERT INTO trader_ops.scenario_version "
                            "(scenario_id, version_no, pace_weight, reason) VALUES (%s, 1, %s, %s)",
                            (scenario_id, weight, note),
                        )
                    db.commit()
                result["scenario_id"] = scenario_id
                st.session_state.pace_result = result
                st.success(f"Saved scenario {scenario_id} (version 1).")
            except mysql.connector.Error as error:
                st.error(f"Could not confirm save (MySQL error {error.errno}).")

show_pace_comparison()

session_id = state["session_id"]
st.subheader(f"Saved scenarios · Session {session_id}")
saved_query = """
    SELECT s.scenario_id AS `Scenario ID`, s.scenario_name AS `Scenario`,
           v.version_no AS `Version`, v.pace_weight AS `Pace weight`,
           v.reason AS `Summary`
    FROM trader_ops.scenario AS s
    JOIN trader_ops.scenario_version AS v ON v.scenario_id = s.scenario_id
    WHERE s.session_id = %s
    ORDER BY v.created_at DESC, s.scenario_id DESC, v.version_no DESC
"""
if not password:
    st.info("Enter your MySQL password and click Load checkpoints to view saved scenarios.")
else:
    try:
        with connect(password) as db:
            with db.cursor(dictionary=True) as cursor:
                cursor.execute(saved_query, (session_id,))
                saved_versions = cursor.fetchall()
        if saved_versions:
            st.dataframe(
                saved_versions,
                column_order=["Scenario ID", "Scenario", "Version", "Pace weight"],
                hide_index=True,
            )
            versions = {
                (row["Scenario ID"], row["Version"]): row for row in saved_versions
            }
            selected_version = st.selectbox(
                "View saved scenario summary",
                options=list(versions),
                format_func=lambda key: f"Scenario {key[0]} · Version {key[1]}",
                key=f"saved_scenario_summary_{session_id}",
            )
            summary = versions[selected_version]["Summary"]
            st.write(summary or "No summary was saved for this version.")
        else:
            st.caption("No scenarios saved for this session yet.")
    except mysql.connector.Error as error:
        st.error(f"Could not load saved scenarios (MySQL error {error.errno}).")
