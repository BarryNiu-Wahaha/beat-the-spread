-- Spark SQL. Input views contain exactly one selected game.
WITH timeline AS (
    SELECT e.*, g.home_team_id,g.away_team_id,
      CASE WHEN actor_team_id IN(g.home_team_id,g.away_team_id) THEN actor_team_id
           WHEN home_text IS NOT NULL AND away_text IS NULL THEN g.home_team_id
           WHEN away_text IS NOT NULL AND home_text IS NULL THEN g.away_team_id END AS team,
      MIN(clock_seconds) OVER (PARTITION BY period_no ORDER BY event_no
        ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS prior_clock,
      MAX(CASE WHEN event_type IN (1,2,3,5,10,12) THEN event_no END)
        OVER (PARTITION BY period_no ORDER BY event_no ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS prior_action,
      MIN(CASE WHEN event_type IN (1,2,3,5,10,13) THEN event_no END)
        OVER (PARTITION BY period_no ORDER BY event_no ROWS BETWEEN 1 FOLLOWING AND UNBOUNDED FOLLOWING) AS next_action,
      COUNT(score_text) OVER (ORDER BY period_no,event_no ROWS UNBOUNDED PRECEDING) AS score_group
    FROM fact_event e JOIN dim_game g USING(game_id)
  ), events AS (
    SELECT timeline.*,COALESCE(MAX(score_text) OVER (PARTITION BY score_group),'0 - 0') AS scoreboard
    FROM timeline
  ), marks AS (
    SELECT e.*, CASE
      WHEN e.event_type=12 THEN 'period_start'
      WHEN e.event_type=13 THEN 'period_end'
      WHEN e.event_type=5 THEN 'turnover'
      WHEN e.event_type=1 AND NOT (n.event_type=3 AND n.action_type=10
        AND n.team=e.team AND n.clock_seconds=e.clock_seconds) THEN 'made_shot'
      WHEN e.event_type=3 AND e.action_type IN (10,12,15) AND e.score_text IS NOT NULL
        AND UPPER(CONCAT_WS(' ',e.home_text,e.away_text)) NOT LIKE '%MISS%' THEN 'made_free_throw'
      WHEN e.event_type=4 AND e.clock_seconds<=e.prior_clock AND e.team<>a.team
        AND (a.event_type=2 OR (a.event_type=3 AND a.action_type IN (10,12,15)
          AND UPPER(CONCAT_WS(' ',a.home_text,a.away_text)) LIKE '%MISS%')) THEN 'defensive_rebound'
    END AS boundary
    FROM events e LEFT JOIN events a ON a.period_no=e.period_no AND a.event_no=e.prior_action
    LEFT JOIN events n ON n.period_no=e.period_no AND n.event_no=e.next_action
  ), bounds AS (
    SELECT marks.*,LAG(event_no) OVER w AS first_event,LAG(clock_seconds) OVER w AS first_clock,
      LAG(scoreboard) OVER w AS first_score,LAG(boundary) OVER w AS first_boundary,
      LAG(team) OVER w AS first_team
    FROM marks WHERE boundary IS NOT NULL
    WINDOW w AS (PARTITION BY period_no ORDER BY event_no)
  ), intervals AS (
    SELECT b.period_no,b.first_event,b.event_no AS last_event,b.first_clock,b.clock_seconds,b.first_score,b.scoreboard,
      b.home_team_id,b.away_team_id,b.boundary,b.first_boundary,
      CASE WHEN b.first_boundary='defensive_rebound' THEN b.first_team
           WHEN b.first_boundary<>'period_start' THEN IF(b.first_team=b.home_team_id,b.away_team_id,b.home_team_id)
           ELSE MIN(CASE WHEN e.event_type IN (1,2,3,5) THEN e.team END) END AS offense,
      SUM(CAST(e.event_type IN (1,2) AND UPPER(CONCAT_WS(' ',e.home_text,e.away_text)) NOT LIKE '%3PT%' AS INT)) AS fg2,
      SUM(CAST(e.event_type IN (1,2) AND UPPER(CONCAT_WS(' ',e.home_text,e.away_text)) LIKE '%3PT%' AS INT)) AS fg3,
      SUM(CAST(e.event_type=3 AS INT)) AS fta,SUM(CAST(e.event_type=5 AS INT)) AS turnovers,
      COUNT(DISTINCT CASE WHEN e.event_type IN (1,2,3,5) THEN e.team END) AS offensive_teams,
      MIN(CASE WHEN e.event_type IN (1,2,3,5) THEN e.team END) AS observed_offense
    FROM bounds b JOIN events e ON e.period_no=b.period_no AND e.event_no>b.first_event AND e.event_no<=b.event_no
    GROUP BY b.period_no,b.first_event,b.event_no,b.first_clock,b.clock_seconds,b.first_score,b.scoreboard,
      b.home_team_id,b.away_team_id,b.boundary,b.first_boundary,b.first_team
  ), totals AS (
    SELECT intervals.*,CAST(SUBSTRING_INDEX(first_score,'-',-1) AS BIGINT) AS home_before,
      CAST(SUBSTRING_INDEX(first_score,'-',1) AS BIGINT) AS away_before,
      CAST(SUBSTRING_INDEX(scoreboard,'-',-1) AS BIGINT) AS home_after,
      CAST(SUBSTRING_INDEX(scoreboard,'-',1) AS BIGINT) AS away_after
    FROM intervals WHERE first_clock>0 OR fg2+fg3+fta+turnovers>0
  )
SELECT period_no, first_event AS start_event, last_event AS end_event,
  'full_game_v1' AS rule_version, offense AS offense_team_id,
  CAST(offense=home_team_id AS INT) AS is_home_offense, first_clock AS start_seconds_remaining,
  IF(offense=home_team_id,home_before-away_before,away_before-home_before) AS start_margin_offense,
  first_boundary AS start_type, boundary AS end_type,
  CASE WHEN offensive_teams<=1 AND (observed_offense IS NULL OR observed_offense=offense)
    AND IF(offense=home_team_id,away_after=away_before,home_after=home_before)
    THEN home_after-home_before+away_after-away_before END AS offense_points,
  first_clock-clock_seconds AS duration_seconds,fg2 AS fg2_attempts,fg3 AS fg3_attempts,
  fta AS offensive_ft_attempts,turnovers
FROM totals
