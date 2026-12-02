import mysql.connector
import csv
from pathlib import Path

import streamlit as st


# Load the 188 possessions exported from MySQL.
csv_path = Path(__file__).with_name("game_replay_0029600012.csv")
with csv_path.open(encoding="utf-8-sig", newline="") as file:
    possessions = list(csv.DictReader(file))

teams = {"Home": "Los Angeles Lakers", "Away": "Phoenix Suns"}


# Keep the current possession when a button is clicked.
if "position" not in st.session_state:
    st.session_state.position = 0


def next_possession():
    st.session_state.position += 1


def restart_replay():
    st.session_state.position = 0
    st.session_state.pop("replay_session_id", None)


# Show the scoreboard at the start of the current possession.
st.title("Game Monitor")
st.caption("Historical replay · November 1, 1996")

position = st.session_state.position
finished = position == len(possessions)

if finished:
    st.subheader("Final")
    home_score, away_score = 96, 82  # Verified against the final score in MySQL.
else:
    row = possessions[position]
    st.subheader(f"Q{row['period_no']} · {row['game_clock']}")
    home_score, away_score = row["home_score"], row["away_score"]

home, away = st.columns(2)
home.metric("Los Angeles Lakers · Home", home_score)
away.metric("Phoenix Suns · Away", away_score)

if not finished:
    st.write(f"On offense: **{teams[row['offense']]}**")
    st.caption(f"Possession {row['possession_no']} of {len(possessions)}")

label = "Finish game" if position >= len(possessions) - 1 else "Next possession"
st.button(label, on_click=next_possession, disabled=finished)
st.button("Restart replay", on_click=restart_replay, disabled=position == 0)

# Save the current possession so the simulator can use the same starting point.
if not finished:
    with st.expander("Save replay progress"):
        with st.form("checkpoint_form"):
            password = st.text_input("MySQL password", type="password")
            save = st.form_submit_button("Save checkpoint")

        if save and not password:
            st.info("Enter the MySQL password to save.")
        elif save:
            try:
                with mysql.connector.connect(
                    host="draftkings-raw.cm1q8c8emi2g.us-east-1.rds.amazonaws.com",
                    port=3306,
                    user="admin",
                    password=password,
                    database="trader_ops",
                    connection_timeout=10,
                ) as db:
                    with db.cursor() as cursor:
                        session_id = st.session_state.get("replay_session_id")
                        if session_id is None:
                            cursor.execute(
                                "INSERT INTO replay_session (game_id) VALUES (%s)",
                                (row["game_id"],),
                            )
                            session_id = cursor.lastrowid

                        cursor.execute(
                            """
                            INSERT INTO session_checkpoint
                                (session_id, period_no, start_event, rule_version)
                            VALUES (%s, %s, %s, %s)
                            ON DUPLICATE KEY UPDATE
                                checkpoint_id = LAST_INSERT_ID(checkpoint_id)
                            """,
                            (session_id, int(row["period_no"]),
                             int(row["start_event"]), row["rule_version"]),
                        )
                        checkpoint_id = cursor.lastrowid
                    db.commit()

                st.session_state.replay_session_id = session_id
                st.success(f"Saved session {session_id}, checkpoint {checkpoint_id}.")
            except mysql.connector.Error as error:
                st.error(f"Could not save checkpoint: {error.msg}")