-- Load the saved possession as the starting state for the simulator.
SELECT
    c.session_id,
    c.checkpoint_id,
    s.game_id,
    c.period_no,
    c.start_event,
    p.start_seconds_remaining AS seconds_left_in_period,
    CASE WHEN p.is_home_offense = 1 THEN 'Home' ELSE 'Away' END AS offense,
    p.start_margin_offense AS offense_lead
FROM trader_ops.session_checkpoint AS c
JOIN trader_ops.replay_session AS s
    ON s.session_id = c.session_id
JOIN nba_sim_dw.fact_possession AS p
    ON p.game_id = s.game_id
   AND p.rule_version = c.rule_version
   AND p.period_no = c.period_no
   AND p.start_event = c.start_event
WHERE c.session_id = 4
  AND c.checkpoint_id = 7;