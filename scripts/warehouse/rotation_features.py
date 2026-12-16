"""Player exposure from completed periods and conservative lineups from observed prefixes."""
from collections import Counter, defaultdict


def valid_player(player):
    # Team rebounds and team turnovers can carry a franchise identifier.
    return 0 < player < 1_000_000_000


def clock_order(event):
    minutes, seconds = map(int, event.clock.split(":"))
    return event.period, -(60 * minutes + seconds), event.eventnum


def participants(event):
    """Primary participants, assists, steals, blocks and jump-ball participants."""
    pairs = [(event.team, event.player)]
    if event.kind in (1, 2, 5, 10):
        pairs.extend([(event.team2, event.player2), (event.team3, event.player3)])
    return [(team, player) for team, player in pairs if valid_player(player)]


class Rotation:
    """One team in one period. Never backfill live observations from later actions."""
    def __init__(self, length):
        self.length = length
        self.active = set()
        self.removed = set()
        self.started = set()
        self.entered = set()
        self.changes = []
        self.error = ""

    def observe(self, player):
        if self.error:
            return
        if player in self.removed:
            self.error = "reappeared_without_sub"
            return
        if player not in self.entered:
            self.started.add(player)
        self.active.add(player)
        if len(self.active) > 5 or len(self.started) > 5:
            self.error = "too_many_players"

    def substitute(self, seconds, outgoing, incoming):
        if self.error:
            return
        self.observe(outgoing)
        if self.error:
            return
        if incoming in self.active or not valid_player(incoming) or not valid_player(outgoing):
            self.error = "invalid_substitution"
            return
        self.active.remove(outgoing)
        self.removed.add(outgoing)
        self.removed.discard(incoming)
        self.active.add(incoming)
        self.entered.add(incoming)
        self.changes.append((seconds, outgoing, incoming))

    def known_five(self):
        if self.error or len(self.active) != 5:
            return ()
        return tuple(sorted(self.active))

    def completed_seconds(self):
        """Retrospective calculation for use only after the game closes."""
        if self.error or len(self.started) != 5:
            return None
        since = dict.fromkeys(self.started, self.length)
        result = Counter()
        for seconds, outgoing, incoming in self.changes:
            if outgoing not in since or incoming in since or not 0 <= seconds <= since[outgoing]:
                return None
            result[outgoing] += since.pop(outgoing) - seconds
            since[incoming] = seconds
        for player, seconds in since.items():
            result[player] += seconds
        if len(since) != 5 or sum(result.values()) != self.length * 5:
            return None
        return result


def observe_event(event, rotations, shots):
    if event.kind == 8:
        if event.team not in rotations or event.team2 != event.team:
            for rotation in rotations.values():
                rotation.error = "unmatched_sub_team"
        else:
            rotations[event.team].substitute(-clock_order(event)[1], event.player, event.player2)
        return
    if event.kind in (1, 2) and event.team in rotations and valid_player(event.player):
        shots[event.team][event.player] += 1
    for team, player in participants(event):
        if team in rotations:
            rotations[team].observe(player)


def track_game(teams, events, starts):
    """Return immutable boundary snapshots plus separate postgame totals for both teams."""
    ordered = defaultdict(list)
    for event in sorted(events, key=clock_order):
        ordered[event.period].append(event)
    queries = defaultdict(list)
    for start in starts:
        queries[start.period_no].append(start)
    minutes = {team: Counter() for team in teams}
    shots = {team: Counter() for team in teams}
    errors = defaultdict(list)
    lineups = {}
    for period in sorted(ordered.keys() | queries.keys()):
        length = 720 if period <= 4 else 300
        rotations = {team: Rotation(length) for team in teams}
        actions = ordered[period]
        pointer = 0
        for start in sorted(queries[period], key=lambda r: (-r.start_seconds_remaining, r.start_event)):
            limit = (period, -start.start_seconds_remaining, start.start_event)
            # No event from the new period can identify starters at the opening snapshot.
            if start.start_type != "period_start":
                while pointer < len(actions) and clock_order(actions[pointer]) <= limit:
                    observe_event(actions[pointer], rotations, shots)
                    pointer += 1
            lineups[period, start.start_event] = {t: r.known_five() for t, r in rotations.items()}
        for event in actions[pointer:]:
            observe_event(event, rotations, shots)
        for team, rotation in rotations.items():
            seconds = rotation.completed_seconds()
            if seconds is None:
                errors[team].append(rotation.error or "unresolved_starters")
            else:
                minutes[team].update(seconds)
    return lineups, shots, minutes, errors
