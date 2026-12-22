"""Point-in-time features. The same functions run on Spark workers and on local fixtures."""
from collections import deque
from datetime import date
import re

WINDOWS = (5, 10, 20, "season")
BOX = ("pts", "fga", "fta", "fg3a", "oreb", "dreb", "tov")
RATES = ("off_rating", "def_rating", "pace", "three_share", "orb_share", "turnover_rate", "ft_rate")
FORM = [f"{name}_{window}" for window in WINDOWS for name in RATES]
FORM_SCHEMA = ("game_id string, season_id int, team_id long, game_date string, prior_date string, "
               "prior_games int, rest_days int, back_to_back int, " +
               ", ".join(name + " double" for name in FORM))

# Defensive personal, shooting, loose ball, inbound, away from play, punching,
# clear path, flagrant, block and take fouls. Technical/offensive/double excluded.
TEAM_FOUL = {1, 2, 3, 5, 6, 8, 9, 14, 15, 27, 28, 29, 31}
OTHER_FOUL = {4, 10, 11, 12, 13, 16, 17, 18, 19, 25, 26, 30}
LIVE_SCHEMA = (
    "game_id string, season_id int, period_no int, start_event int, seq int, "
    "team_fouls int, late_fouls int, offense_fouls int, offense_late int, "
    "bonus int, after_timeout int, recent_seconds array<int>, "
    "start_credit int, end_credit int, defense_offsets array<int>, "
    "offense_offsets array<int>, timeout_during int"
)


def team_rows(game):
    """One row per team. Both sides use the same estimated possession denominator."""
    def side_stats(side):
        return [int(game[f"{name}_{side}"]) for name in BOX]
    home, away = side_stats("home"), side_stats("away")
    def estimate(stats):
        _, attempts, ft, _, offensive_rebounds, _, turnovers = stats
        return attempts + .44 * ft - offensive_rebounds + turnovers
    possessions = (estimate(home) + estimate(away)) / 2
    if possessions <= 0 or game["min"] < 240 or (game["min"] - 240) % 25:
        raise ValueError("Invalid team minutes or estimated possessions")
    for side, own, opponent in (("home", home, away), ("away", away, home)):
        points, shots, ft, threes, oreb, _, turnovers = own
        totals = (points, opponent[0], possessions, game["min"], shots, threes,
                  oreb, oreb + opponent[5], turnovers, ft)
        yield (int(game["season_id"]), int(game[f"team_id_{side}"])), (
            str(game["game_date"])[:10], game["game_id"], totals)


def team_history(item):
    """Shift before calculating rolling ratios. Reset the history at each season."""
    (season, team), games = item
    previous = None
    prefix = [(0.,) * 10]
    for day, gid, totals in sorted(games):
        rest = None
        if previous is not None:
            rest = (date.fromisoformat(day) - date.fromisoformat(previous)).days - 1
            if rest < 0:
                raise ValueError("Ambiguous game order within a team day")
        count = len(prefix) - 1
        values = []
        for window in WINDOWS:
            if count == 0:
                values.extend([None] * len(RATES))
                continue
            begin = 0 if window == "season" else max(0, count - window)
            pts, allowed, poss, minutes, fga, threes, orb, chances, tov, fta = (
                end - start for end, start in zip(prefix[-1], prefix[begin]))
            values.extend((100 * pts / poss, 100 * allowed / poss, 240 * poss / minutes,
                           threes / fga, orb / chances if chances else None,
                           100 * tov / poss, fta / fga))
        yield (gid, season, team, day, previous, count, rest,
               None if rest is None else int(rest == 0), *values)
        prefix.append(tuple(a + b for a, b in zip(prefix[-1], totals)))
        previous = day


def in_bonus(period, clock, fouls, late):
    """Would the defense's next ordinary foul draw a penalty?"""
    return int(fouls >= (4 if period <= 4 else 3) or (clock <= 120 and late >= 1))


def parse_events(events):
    """Deduplicate source events, rejecting different records at the same boundary."""
    unique = {}
    for event in events:
        key = (event.period, event.eventnum)
        if key in unique and unique[key] != event:
            raise ValueError("Conflicting source events")
        unique[key] = event
    turnovers, actions = {}, []
    for (period, number), event in unique.items():
        minute, second = map(int, event.pctimestring.split(":"))
        clock = 60 * minute + second
        action = event.eventmsgactiontype
        if event.eventmsgtype == 5:
            descriptions = [text.upper() if isinstance(text, str) else ""
                            for text in (event.homedescription, event.visitordescription)]
            home, away = (bool(re.search(r"\bSTEAL\b", text)) for text in descriptions)
            if (home and away) or not any(descriptions):
                raise ValueError("Unclear turnover credit")
            turnovers[period, number] = (clock, home, away)
        elif event.eventmsgtype == 6:
            if action in TEAM_FOUL:
                actions.append((period, -clock, number, int(float(event.player1_team_id))))
            elif action not in OTHER_FOUL:
                raise ValueError(f"Unclassified foul type {action}")
        elif event.eventmsgtype == 9 and action in (1, 2, 7):
            actions.append((period, -clock, number, None))
    return turnovers, sorted(actions)

def possession_states(game, rows, events):
    """Follow the warehouse boundary chain, not the potentially reversed event IDs."""
    turnovers, actions = parse_events(events)
    by_start = {(r.period_no, r.start_event): r for r in rows}
    if len(by_start) != len(rows):
        raise ValueError("Repeated possession boundary")
    home, away = int(game.home_team_id), int(game.away_team_id)
    pointer = seq = 0

    def credit(period, number, seconds, recipient):
        tick, home_steal, away_steal = turnovers[period, number]
        if tick != seconds or (home_steal and recipient != home) or (away_steal and recipient != away):
            raise ValueError("Turnover does not match the boundary")
        return int(home_steal or away_steal)

    for period in sorted({r.period_no for r in rows}):
        first, = [r for r in rows if r.period_no == period and r.start_type == "period_start"]
        key = period, first.start_event
        fouls, late = {home: 0, away: 0}, {home: 0, away: 0}
        clock = 720 if period <= 4 else 300
        recent = deque(maxlen=10)
        after_timeout = 0
        while key in by_start:
            row = by_start.pop(key)
            attack = row.offense_team_id
            defense = away if attack == home else home
            if attack not in fouls or row.start_seconds_remaining != clock:
                raise ValueError("Invalid team or discontinuous clock")
            end = clock - row.duration_seconds
            start_tag = credit(period, row.start_event, clock, attack) if row.start_type == "turnover" else 0
            end_tag = credit(period, row.end_event, end, defense) if row.end_type == "turnover" else 0

            # Snapshot first. A same-second timeout booked later cannot change this state.
            state = (game.game_id, int(game.season_id), period, row.start_event, seq,
                     fouls[defense], late[defense], fouls[attack], late[attack],
                     in_bonus(period, clock, fouls[defense], late[defense]), after_timeout,
                     list(recent), start_tag, end_tag)
            after_timeout = 0
            offsets = {home: [], away: []}
            limit = (period, -end, row.end_event)
            while pointer < len(actions) and actions[pointer][:3] <= limit:
                event_period, neg_clock, _, team = actions[pointer]
                pointer += 1
                if event_period < period:
                    continue
                if team is None:
                    after_timeout = 1
                else:
                    fouls[team] += 1
                    late[team] += int(-neg_clock <= 120)
                    offsets[team].append(clock + neg_clock)
            yield (*state, offsets[defense], offsets[attack], after_timeout)
            recent.append(row.duration_seconds)
            clock = end
            key = period, row.end_event
            seq += 1
        if clock:
            raise ValueError("Incomplete period")
    if by_start or seq != game.possessions:
        raise ValueError("Possession count disagrees with audit")
