"""Build one EMR forecast request from a confirmed replay possession start."""


EMR_MODEL_VERSION = "emr_conditional_v1"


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
