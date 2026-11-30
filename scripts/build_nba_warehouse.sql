-- MySQL 8.0+ / Workbench. Run the whole file on one connection.
-- Replace original_warehouse below if your source schema has a different name.
-- Target nba_sim_dw is reserved for this project. Use a schema you own.
-- Needs SELECT on source; CREATE, SELECT, INSERT, UPDATE, DELETE, REFERENCES,
-- CREATE VIEW, CREATE ROUTINE, ALTER ROUTINE and EXECUTE on the target.
-- Source may lack a game_id index: even the pilot can scan play_by_play once.
SET @load_game = '0029600012';
CREATE DATABASE IF NOT EXISTS nba_sim_dw CHARACTER SET utf8mb4;
USE nba_sim_dw;

CREATE TABLE IF NOT EXISTS dim_team (
  team_id BIGINT PRIMARY KEY, abbreviation VARCHAR(12), full_name VARCHAR(120)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS dim_date (
  game_date DATE PRIMARY KEY, calendar_year SMALLINT, calendar_month TINYINT
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS dim_game (
  game_id VARCHAR(20) PRIMARY KEY, game_date DATE NOT NULL, season_id VARCHAR(16),
  season_type VARCHAR(40), home_team_id BIGINT NOT NULL, away_team_id BIGINT NOT NULL,
  home_final INT NOT NULL, away_final INT NOT NULL,
  FOREIGN KEY (game_date) REFERENCES dim_date(game_date),
  FOREIGN KEY (home_team_id) REFERENCES dim_team(team_id),
  FOREIGN KEY (away_team_id) REFERENCES dim_team(team_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS fact_event (
  game_id VARCHAR(20) NOT NULL, period_no SMALLINT NOT NULL, event_no INT NOT NULL,
  clock_seconds INT NOT NULL, event_type INT NOT NULL, action_type INT,
  actor_team_id BIGINT, home_text TEXT, away_text TEXT, neutral_text TEXT,
  score_text VARCHAR(50), PRIMARY KEY(game_id, period_no, event_no),
  FOREIGN KEY (game_id) REFERENCES dim_game(game_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS fact_possession (
  game_id VARCHAR(20) NOT NULL, period_no SMALLINT NOT NULL, start_event INT NOT NULL,
  end_event INT NOT NULL, rule_version VARCHAR(24) NOT NULL,
  offense_team_id BIGINT NOT NULL, is_home_offense BOOLEAN NOT NULL,
  start_seconds_remaining INT NOT NULL, start_margin_offense INT NOT NULL,
  start_type VARCHAR(32) NOT NULL, end_type VARCHAR(32) NOT NULL,
  offense_points INT NOT NULL, duration_seconds INT NOT NULL,
  fg2_attempts INT NOT NULL, fg3_attempts INT NOT NULL,
  offensive_ft_attempts INT NOT NULL, turnovers INT NOT NULL,
  PRIMARY KEY(game_id, period_no, start_event, rule_version),
  INDEX state_lookup(rule_version,start_type,period_no,start_seconds_remaining,start_margin_offense),
  FOREIGN KEY(game_id,period_no,start_event) REFERENCES fact_event(game_id,period_no,event_no),
  FOREIGN KEY(game_id,period_no,end_event) REFERENCES fact_event(game_id,period_no,event_no)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS fact_possession_pilot LIKE fact_possession;

-- One transaction per game. A failed validation restores its previous load.
DROP PROCEDURE IF EXISTS load_historical_game_v1;
DELIMITER $$
CREATE PROCEDURE load_historical_game_v1(IN wanted VARCHAR(20))
BEGIN
  DECLARE n INT;
  DECLARE last_score VARCHAR(50);
  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
  START TRANSACTION;
  SELECT COUNT(*) INTO n FROM original_warehouse.game
    WHERE game_id=wanted AND season_type='Regular Season';
  IF n<>1 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Expected exactly one regular-season game'; END IF;

  INSERT INTO dim_team
    SELECT id,abbreviation,full_name FROM original_warehouse.team
    ON DUPLICATE KEY UPDATE abbreviation=VALUES(abbreviation),full_name=VALUES(full_name);
  INSERT INTO dim_date
    SELECT DATE(game_date),YEAR(game_date),MONTH(game_date) FROM original_warehouse.game
    WHERE game_id=wanted AND season_type='Regular Season'
    ON DUPLICATE KEY UPDATE calendar_year=VALUES(calendar_year);
  INSERT INTO dim_game
    SELECT game_id,DATE(game_date),season_id,season_type,
           CAST(SUBSTRING_INDEX(team_id_home,'.',1) AS UNSIGNED),
           CAST(SUBSTRING_INDEX(team_id_away,'.',1) AS UNSIGNED),pts_home,pts_away
    FROM original_warehouse.game WHERE game_id=wanted AND season_type='Regular Season'
    ON DUPLICATE KEY UPDATE game_date=VALUES(game_date),season_id=VALUES(season_id),
      home_team_id=VALUES(home_team_id),away_team_id=VALUES(away_team_id),
      home_final=VALUES(home_final),away_final=VALUES(away_final);
  DELETE FROM fact_possession_pilot WHERE game_id=wanted;
  DELETE FROM fact_possession WHERE game_id=wanted;
  DELETE FROM fact_event WHERE game_id=wanted;
  INSERT INTO fact_event
    SELECT game_id,period,eventnum,
      CASE WHEN pctimestring REGEXP '^[0-9]{1,2}:[0-5][0-9]$'
        THEN 60*CAST(SUBSTRING_INDEX(pctimestring,':',1) AS UNSIGNED)
             + CAST(SUBSTRING_INDEX(pctimestring,':',-1) AS UNSIGNED) END,
      eventmsgtype,eventmsgactiontype,
      CASE WHEN player1_team_id REGEXP '^[0-9]+([.]0+)?$'
        THEN CAST(SUBSTRING_INDEX(player1_team_id,'.',1) AS UNSIGNED) END,
      homedescription,visitordescription,neutraldescription,NULLIF(TRIM(score),'')
    FROM original_warehouse.play_by_play WHERE game_id=wanted;
  SET n=ROW_COUNT();
  IF n=0 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='No play-by-play for game'; END IF;
  IF EXISTS(SELECT 1 FROM fact_event WHERE game_id=wanted AND
    (period_no<1 OR clock_seconds>IF(period_no<=4,720,300) OR
     (score_text IS NOT NULL AND score_text NOT REGEXP '^[0-9]+ *- *[0-9]+$') OR
     (event_type=1 AND score_text IS NULL))) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Invalid clock or scoring event; inspect source';
  END IF;
  SELECT score_text INTO last_score FROM fact_event WHERE game_id=wanted AND score_text IS NOT NULL
    ORDER BY period_no DESC,event_no DESC LIMIT 1;
  IF last_score IS NULL OR NOT EXISTS(SELECT 1 FROM dim_game WHERE game_id=wanted
    AND away_final=CAST(SUBSTRING_INDEX(last_score,'-',1) AS UNSIGNED)
    AND home_final=CAST(SUBSTRING_INDEX(last_score,'-',-1) AS UNSIGNED)) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Final play-by-play score differs from game totals';
  END IF;

  -- Pilot: only uninterrupted possessions starting at a defensive rebound.
  -- Look ahead inside the same period; require explicit team evidence.
  -- Ordinary free-throw possessions are reconstructed in the second pass below.
  INSERT INTO fact_possession_pilot
  WITH ordered AS (
    SELECT e.*,g.home_team_id,g.away_team_id,
      COUNT(score_text) OVER (ORDER BY period_no,event_no ROWS UNBOUNDED PRECEDING) AS score_group,
      LAG(event_type) OVER w AS prev_type,LAG(actor_team_id) OVER w AS prev_team,
      LEAD(event_type) OVER w AS t1,LEAD(actor_team_id) OVER w AS a1,
      LEAD(event_no) OVER w AS e1,LEAD(clock_seconds) OVER w AS c1,
      LEAD(score_text) OVER w AS s1,
      LEAD(CONCAT_WS(' ',home_text,away_text)) OVER w AS description1,
      LEAD(event_type,2) OVER w AS t2,LEAD(actor_team_id,2) OVER w AS a2,
      LEAD(event_no,2) OVER w AS e2,LEAD(clock_seconds,2) OVER w AS c2
    FROM fact_event e JOIN dim_game g USING(game_id) WHERE e.game_id=wanted
    WINDOW w AS (PARTITION BY game_id,period_no ORDER BY event_no)
  ), scored AS (
    SELECT ordered.*, COALESCE(MAX(score_text) OVER(PARTITION BY score_group),'0 - 0') AS start_score
    FROM ordered
  ), candidates AS (
    SELECT scored.*,IF(actor_team_id=home_team_id,away_team_id,home_team_id) AS opponent,
      CASE WHEN t1 IN (1,2) AND UPPER(description1) LIKE '%3PT%' THEN 1 ELSE 0 END AS three,
      CAST(SUBSTRING_INDEX(start_score,'-',-1) AS SIGNED) AS hs,
      CAST(SUBSTRING_INDEX(start_score,'-',1) AS SIGNED) AS avs
    FROM scored WHERE event_type=4 AND prev_type=2 AND a1=actor_team_id
      AND actor_team_id IN(home_team_id,away_team_id)
  )
  SELECT game_id,period_no,event_no,IF(t1=2,e2,e1),'rebound_pilot_v1',
    actor_team_id,actor_team_id=home_team_id,clock_seconds,
    IF(actor_team_id=home_team_id,hs-avs,avs-hs),'defensive_rebound',
    CASE t1 WHEN 1 THEN 'made_shot' WHEN 2 THEN 'defensive_rebound' ELSE 'turnover' END,
    IF(t1=1,2+three,0),clock_seconds-IF(t1=2,c2,c1),
    IF(t1 IN(1,2),1-three,0),three,0,t1=5
  FROM candidates WHERE prev_team=opponent AND c1<=clock_seconds
    AND (t1=5 OR (t1=2 AND t2=4 AND a2=opponent AND c2<=c1)
      OR (t1=1 AND t2 IN (1,2,5) AND a2=opponent AND
        CAST(SUBSTRING_INDEX(s1,'-',-1) AS SIGNED)=hs+IF(actor_team_id=home_team_id,2+three,0)
        AND CAST(SUBSTRING_INDEX(s1,'-',1) AS SIGNED)=avs+IF(actor_team_id=away_team_id,2+three,0)));
  -- Extend the rebound pilot with ordinary FT trips. Each transition consumes
  -- one ordered event. Unrecognised events stop that path, leaving it in fact_event.
  INSERT INTO fact_possession_pilot
  WITH RECURSIVE ordered AS (
    SELECT e.*, g.home_team_id, g.away_team_id,
      ROW_NUMBER() OVER w AS seq,
      LAG(event_type) OVER w AS prev_type, LAG(actor_team_id) OVER w AS prev_team,
      COUNT(score_text) OVER (ORDER BY period_no,event_no ROWS UNBOUNDED PRECEDING) AS score_group
    FROM fact_event e JOIN dim_game g USING(game_id) WHERE e.game_id=wanted
    WINDOW w AS (PARTITION BY period_no ORDER BY event_no)
  ), scores AS (
    SELECT ordered.*, COALESCE(MAX(score_text) OVER (PARTITION BY score_group),'0 - 0') AS score_now
    FROM ordered
  ), points AS (
    SELECT scores.*, CAST(SUBSTRING_INDEX(score_now,'-',1) AS SIGNED) AS away_pts,
      CAST(SUBSTRING_INDEX(score_now,'-',-1) AS SIGNED) AS home_pts,
      UPPER(CONCAT_WS(' ',home_text,away_text)) AS description
    FROM scores
  ), changes AS (
    SELECT points.*, home_pts-LAG(home_pts,1,0) OVER w AS dh,
      away_pts-LAG(away_pts,1,0) OVER w AS da
    FROM points WINDOW w AS (ORDER BY period_no,event_no)
  ), sides AS (
    SELECT home_team_id AS offense, away_team_id AS defense FROM dim_game WHERE game_id=wanted
    UNION ALL
    SELECT away_team_id,home_team_id FROM dim_game WHERE game_id=wanted
  ), plays AS (
    SELECT c.*, s.offense,s.defense,IF(s.offense=home_team_id,dh,da) AS scored,
      IF(s.offense=home_team_id,da,dh) AS conceded
    FROM changes c CROSS JOIN sides s
  ), tokens AS (
    SELECT plays.*,
      CASE
        WHEN conceded<>0 THEN NULL
        WHEN event_type=1 AND actor_team_id=offense AND scored=2+(description LIKE '%3PT%') THEN 'basket'
        WHEN event_type=3 AND actor_team_id=offense AND action_type BETWEEN 10 AND 15
          AND ((scored=0 AND description LIKE '%MISS%') OR (scored=1 AND description NOT LIKE '%MISS%'))
          THEN CONCAT('ft',action_type,IF(scored=1,'m','x'))
        WHEN scored<>0 THEN NULL
        WHEN event_type IN (8,9) THEN 'pause'
        WHEN event_type=6 AND actor_team_id=defense AND action_type IN (1,2) THEN 'foul'
        WHEN event_type=2 AND actor_team_id=offense THEN 'miss'
        WHEN event_type=4 AND actor_team_id=offense THEN 'oreb'
        WHEN event_type=4 AND actor_team_id=defense THEN 'dreb'
        WHEN event_type=4 AND description REGEXP '(^| )[^()]* REBOUND *$' THEN 'team_reb'
        WHEN event_type=5 AND actor_team_id=offense THEN 'turnover'
      END AS token
    FROM plays
  ), edges AS (
    SELECT CAST('live' AS CHAR(16)) AS phase, CAST('foul' AS CHAR(16)) AS token, CAST('fouled' AS CHAR(16)) AS dest
    UNION ALL SELECT 'live','miss','loose'
    UNION ALL SELECT 'live','basket','made'
    UNION ALL SELECT 'live','turnover','end_to'
    UNION ALL SELECT 'loose','oreb','live'
    UNION ALL SELECT 'loose','dreb','end_reb'
    UNION ALL SELECT 'made','foul','and_one'
    UNION ALL SELECT 'and_one','ft10m','made_ft'
    UNION ALL SELECT 'and_one','ft10x','loose'
    UNION ALL SELECT 'fouled','ft11m','two_last'
    UNION ALL SELECT 'fouled','ft11x','two_last'
    UNION ALL SELECT 'two_last','ft12m','made_ft'
    UNION ALL SELECT 'two_last','ft12x','loose'
    UNION ALL SELECT 'fouled','ft13m','three_mid'
    UNION ALL SELECT 'fouled','ft13x','three_mid'
    UNION ALL SELECT 'three_mid','ft14m','three_last'
    UNION ALL SELECT 'three_mid','ft14x','three_last'
    UNION ALL SELECT 'three_last','ft15m','made_ft'
    UNION ALL SELECT 'three_last','ft15x','loose'
  ), paths AS (
    SELECT period_no,seq,event_no AS start_event,offense,clock_seconds AS start_clock,
      IF(offense=home_team_id,home_pts-away_pts,away_pts-home_pts) AS margin,
      CAST('live' AS CHAR(16)) AS phase,0 AS total_pts,0 AS fg2,0 AS fg3,0 AS fta
    FROM tokens
    WHERE token='oreb' AND prev_type=2 AND prev_team=defense
    UNION ALL
    SELECT p.period_no,t.seq,p.start_event,p.offense,p.start_clock,p.margin,
      COALESCE(edge.dest,p.phase),p.total_pts+t.scored,
      p.fg2+(t.event_type IN (1,2) AND t.description NOT LIKE '%3PT%'),
      p.fg3+(t.event_type IN (1,2) AND t.description LIKE '%3PT%'),p.fta+(t.event_type=3)
    FROM paths p JOIN tokens t ON t.period_no=p.period_no AND t.offense=p.offense AND t.seq=p.seq+1
    JOIN ordered prior ON prior.period_no=p.period_no AND prior.seq=p.seq
    LEFT JOIN edges edge ON edge.phase=p.phase AND edge.token=t.token
    WHERE t.clock_seconds<=prior.clock_seconds AND (
      edge.dest IS NOT NULL OR
      (t.token='pause' AND p.phase NOT IN ('end_reb','end_to','made_ft')) OR
      (p.phase IN ('two_last','three_mid','three_last') AND prior.clock_seconds=t.clock_seconds
        AND t.event_type=4 AND t.description REGEXP '(^| )[^()]* REBOUND *$' AND t.scored=0 AND t.conceded=0)
    ) AND (t.event_type<>3 OR t.clock_seconds=prior.clock_seconds)
  ), active_events AS (
    SELECT period_no,seq,event_type,actor_team_id,
      LEAD(event_type) OVER w AS next_type, LEAD(actor_team_id) OVER w AS next_team
    FROM ordered WHERE event_type NOT IN (8,9)
    WINDOW w AS (PARTITION BY period_no ORDER BY seq)
  )
  SELECT wanted,p.period_no,p.start_event,t.event_no,'rebound_ft_v2',p.offense,
    p.offense=t.home_team_id,p.start_clock,p.margin,'defensive_rebound',
    CASE p.phase WHEN 'end_reb' THEN 'defensive_rebound' WHEN 'end_to' THEN 'turnover'
      WHEN 'made' THEN 'made_shot' ELSE 'made_free_throw' END,
    p.total_pts,p.start_clock-t.clock_seconds,p.fg2,p.fg3,p.fta,p.phase='end_to'
  FROM paths p JOIN tokens t ON t.period_no=p.period_no AND t.seq=p.seq AND t.offense=p.offense
  JOIN active_events a ON a.period_no=p.period_no AND a.seq=p.seq
  WHERE p.fta>0 AND (p.phase IN ('end_reb','end_to') OR
    (p.phase IN ('made','made_ft') AND (a.next_type=13 OR
      (a.next_type IN (1,2,5) AND a.next_team=t.defense))));
  -- Build full-game intervals independently of the restricted pilot.
  -- A boundary event closes the old offense and timestamps the next start.
  -- Keep supporting event IDs, even when both boundaries share a clock.
  IF EXISTS (SELECT 1 FROM fact_event WHERE game_id=wanted AND
    ((event_type=3 AND COALESCE(action_type,-1) NOT BETWEEN 10 AND 15)
      OR event_type NOT IN (1,2,3,4,5,6,7,8,9,10,11,12,13))) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Unsupported event or special FT; review before publishing full game';
  END IF;
  INSERT INTO fact_possession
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
    FROM fact_event e JOIN dim_game g USING(game_id) WHERE e.game_id=wanted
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
      SUM(e.event_type IN (1,2) AND UPPER(CONCAT_WS(' ',e.home_text,e.away_text)) NOT LIKE '%3PT%') AS fg2,
      SUM(e.event_type IN (1,2) AND UPPER(CONCAT_WS(' ',e.home_text,e.away_text)) LIKE '%3PT%') AS fg3,
      SUM(e.event_type=3) AS fta,SUM(e.event_type=5) AS turnovers,
      COUNT(DISTINCT CASE WHEN e.event_type IN (1,2,3,5) THEN e.team END) AS offensive_teams,
      MIN(CASE WHEN e.event_type IN (1,2,3,5) THEN e.team END) AS observed_offense
    FROM bounds b JOIN events e ON e.period_no=b.period_no AND e.event_no>b.first_event AND e.event_no<=b.event_no
    GROUP BY b.period_no,b.first_event,b.event_no,b.first_clock,b.clock_seconds,b.first_score,b.scoreboard,
      b.home_team_id,b.away_team_id,b.boundary,b.first_boundary,b.first_team
  ), totals AS (
    SELECT intervals.*,CAST(SUBSTRING_INDEX(first_score,'-',-1) AS SIGNED) AS home_before,
      CAST(SUBSTRING_INDEX(first_score,'-',1) AS SIGNED) AS away_before,
      CAST(SUBSTRING_INDEX(scoreboard,'-',-1) AS SIGNED) AS home_after,
      CAST(SUBSTRING_INDEX(scoreboard,'-',1) AS SIGNED) AS away_after
    FROM intervals WHERE first_clock>0 OR fg2+fg3+fta+turnovers>0
  )
  SELECT wanted,period_no,first_event,last_event,'full_game_v1',offense,offense=home_team_id,first_clock,
    IF(offense=home_team_id,home_before-away_before,away_before-home_before),first_boundary,boundary,
    CASE WHEN offensive_teams<=1 AND (observed_offense IS NULL OR observed_offense=offense)
      AND IF(offense=home_team_id,away_after=away_before,home_after=home_before)
      THEN home_after-home_before+away_after-away_before END,
    first_clock-clock_seconds,fg2,fg3,fta,turnovers FROM totals;
  IF EXISTS (SELECT 1 FROM fact_possession WHERE game_id=wanted AND (offense_points<0 OR duration_seconds<0))
    OR EXISTS (SELECT 1 FROM dim_game g WHERE g.game_id=wanted AND
      (g.home_final<>(SELECT COALESCE(SUM(offense_points),0) FROM fact_possession WHERE game_id=wanted AND is_home_offense=1)
       OR g.away_final<>(SELECT COALESCE(SUM(offense_points),0) FROM fact_possession WHERE game_id=wanted AND is_home_offense=0)))
    THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Full-game score or duration mismatch'; END IF;
  -- A published game must cover every period clock, shot, ordinary FT and turnover.
  IF EXISTS (
    WITH src AS (
      SELECT period_no, SUM(event_type=12) AS starts, SUM(event_type=13) AS ends,
        MAX(IF(event_type=13,score_text,NULL)) AS final_score,
        SUM(event_type IN (1,2)) AS shots, SUM(event_type=3) AS ft, SUM(event_type=5) AS tos
      FROM fact_event WHERE game_id=wanted GROUP BY period_no
    ), periods AS (
      SELECT period_no, SUM(duration_seconds) AS elapsed,
        SUM(IF(is_home_offense,offense_points,0)) AS hp, SUM(IF(is_home_offense,0,offense_points)) AS ap,
        SUM(fg2_attempts+fg3_attempts) AS shots, SUM(offensive_ft_attempts) AS ft, SUM(turnovers) AS tos
      FROM fact_possession WHERE game_id=wanted GROUP BY period_no
    ), checked AS (
      SELECT periods.*, SUM(hp) OVER (ORDER BY period_no) AS home_total,
        SUM(ap) OVER (ORDER BY period_no) AS away_total FROM periods
    )
    SELECT 1 FROM src LEFT JOIN checked USING(period_no)
    WHERE checked.period_no IS NULL OR starts<>1 OR ends<>1 OR final_score IS NULL
      OR elapsed<>IF(period_no<=4,720,300) OR src.shots<>checked.shots
      OR src.ft<>checked.ft OR src.tos<>checked.tos
      OR home_total<>CAST(SUBSTRING_INDEX(final_score,'-',-1) AS UNSIGNED)
      OR away_total<>CAST(SUBSTRING_INDEX(final_score,'-',1) AS UNSIGNED)
  ) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Period clock, points or event counts do not reconcile'; END IF;
  COMMIT;
END$$
DELIMITER ;

CALL load_historical_game_v1(@load_game);
SELECT g.game_id,g.home_final,g.away_final,
 (SELECT COUNT(*) FROM fact_event WHERE game_id=g.game_id) AS loaded_events,
 (SELECT COUNT(*) FROM fact_possession_pilot WHERE game_id=g.game_id) AS pilot_possessions,
 (SELECT COUNT(*) FROM fact_possession WHERE game_id=g.game_id) AS full_game_possessions
FROM dim_game g WHERE g.game_id=@load_game;
SELECT period_no, SUM(is_home_offense) AS home_possessions, SUM(1-is_home_offense) AS away_possessions,
 SUM(IF(is_home_offense,offense_points,0)) AS home_points, SUM(IF(is_home_offense,0,offense_points)) AS away_points,
 SUM(duration_seconds) AS game_clock_seconds
FROM fact_possession WHERE game_id=@load_game GROUP BY period_no ORDER BY period_no;
SELECT * FROM fact_possession WHERE game_id=@load_game ORDER BY period_no,start_event;
