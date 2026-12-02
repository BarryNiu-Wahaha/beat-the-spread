-- Preview the first 10 possessions of the selected game.
SELECT *
FROM nba_sim_dw.fact_possession
WHERE game_id = '0029600012'
ORDER BY period_no, start_event, rule_version
LIMIT 10;

-- Count the possessions and check whether each team's total points match the final score.
SELECT
    COUNT(*) AS possessions,
    SUM(CASE WHEN p.is_home_offense = 1 THEN p.offense_points ELSE 0 END) AS replay_home,
    g.home_final AS actual_home,
    SUM(CASE WHEN p.is_home_offense = 0 THEN p.offense_points ELSE 0 END) AS replay_away,
    g.away_final AS actual_away
FROM nba_sim_dw.fact_possession AS p
JOIN nba_sim_dw.dim_game AS g ON g.game_id = p.game_id
WHERE p.game_id = '0029600012'
  AND p.rule_version = 'full_game_v1'
GROUP BY g.game_id, g.home_final, g.away_final;


-- Show the game clock, score, and team with the ball at the start of each possession.
-- Build the full-game scoreboard and identify each possession for replay.
SELECT game_id, rule_version, start_event,
    ROW_NUMBER() OVER (ORDER BY period_no, start_event) AS possession_no,
    period_no,
    CONCAT(
        FLOOR(start_seconds_remaining / 60), ':',
        LPAD(MOD(start_seconds_remaining, 60), 2, '0')
    ) AS game_clock,
    COALESCE(SUM(CASE WHEN is_home_offense = 1 THEN offense_points ELSE 0 END)
             OVER prior_possessions, 0) AS home_score,
    COALESCE(SUM(CASE WHEN is_home_offense = 0 THEN offense_points ELSE 0 END)
             OVER prior_possessions, 0) AS away_score,
    CASE WHEN is_home_offense = 1 THEN 'Home' ELSE 'Away' END AS offense
FROM nba_sim_dw.fact_possession
WHERE game_id = '0029600012'
  AND rule_version = 'full_game_v1'
WINDOW prior_possessions AS (
    ORDER BY period_no, start_event
    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
)
ORDER BY period_no, start_event;
