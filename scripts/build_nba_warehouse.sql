-- MySQL 8.0+ / Workbench. Run the whole file on one connection.
-- Replace every nba_source below if your source schema has a different name.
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

-- One transaction per game. A failed validation restores its previous load.
DROP PROCEDURE IF EXISTS load_historical_game_v1;
DELIMITER $$
CREATE PROCEDURE load_historical_game_v1(IN wanted VARCHAR(20))
BEGIN
  DECLARE n INT;
  DECLARE last_score VARCHAR(50);
  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
  START TRANSACTION;
  SELECT COUNT(*) INTO n FROM nba_source.game
    WHERE game_id=wanted AND season_type='Regular Season';
  IF n<>1 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Expected exactly one regular-season game'; END IF;

  INSERT INTO dim_team
    SELECT id,abbreviation,full_name FROM nba_source.team
    ON DUPLICATE KEY UPDATE abbreviation=VALUES(abbreviation),full_name=VALUES(full_name);
  INSERT INTO dim_date
    SELECT DATE(game_date),YEAR(game_date),MONTH(game_date) FROM nba_source.game
    WHERE game_id=wanted AND season_type='Regular Season'
    ON DUPLICATE KEY UPDATE calendar_year=VALUES(calendar_year);
  INSERT INTO dim_game
    SELECT game_id,DATE(game_date),season_id,season_type,
           CAST(SUBSTRING_INDEX(team_id_home,'.',1) AS UNSIGNED),
           CAST(SUBSTRING_INDEX(team_id_away,'.',1) AS UNSIGNED),pts_home,pts_away
    FROM nba_source.game WHERE game_id=wanted AND season_type='Regular Season'
    ON DUPLICATE KEY UPDATE game_date=VALUES(game_date),season_id=VALUES(season_id),
      home_team_id=VALUES(home_team_id),away_team_id=VALUES(away_team_id),
      home_final=VALUES(home_final),away_final=VALUES(away_final);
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
    FROM nba_source.play_by_play WHERE game_id=wanted;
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
  -- Preserve all other events, including FTs, for later reconstruction.
  INSERT INTO fact_possession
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
  COMMIT;
END$$
DELIMITER ;

CALL load_historical_game_v1(@load_game);
SELECT g.game_id,g.game_date,g.home_final,g.away_final,
 (SELECT COUNT(*) FROM fact_event e WHERE e.game_id=g.game_id) AS loaded_events,
 (SELECT COUNT(*) FROM fact_possession p WHERE p.game_id=g.game_id) AS pilot_possessions
FROM dim_game g WHERE g.game_id=@load_game;
-- Known check for 0029600012: start event 4, end event 6, 0 points, 16s, one 3PA.
SELECT * FROM fact_possession WHERE game_id=@load_game ORDER BY period_no,start_event LIMIT 20;
-- Additional games: CALL nba_sim_dw.load_historical_game_v1('...'); one ID per call.
-- This restricted sample is for checking ETL, not for estimating league rates.
