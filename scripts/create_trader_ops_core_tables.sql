SELECT VERSION() AS mysql_version, CURRENT_USER() AS connected_as;
SHOW TABLES FROM original_warehouse;
SHOW TABLES FROM nba_sim_dw;
SHOW GRANTS FOR CURRENT_USER;


CREATE DATABASE IF NOT EXISTS trader_ops
    CHARACTER SET utf8mb4;

USE trader_ops;
SELECT DATABASE() AS current_schema;
SHOW TABLES;




USE trader_ops;

CREATE TABLE IF NOT EXISTS replay_session (
    session_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    game_id VARCHAR(20) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE = InnoDB;

CREATE TABLE IF NOT EXISTS session_checkpoint (
    checkpoint_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    session_id BIGINT UNSIGNED NOT NULL,
    period_no SMALLINT NOT NULL,
    start_event INT NOT NULL,
    rule_version VARCHAR(24) NOT NULL,
    UNIQUE KEY uq_session_possession
        (session_id, period_no, start_event, rule_version),
    CONSTRAINT fk_checkpoint_session
        FOREIGN KEY (session_id) REFERENCES replay_session (session_id)
) ENGINE = InnoDB;

SHOW TABLES FROM trader_ops;

SHOW TABLES FROM nba_sim_dw;

SELECT COLUMN_NAME, COLUMN_TYPE, COLUMN_KEY
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = 'nba_sim_dw'
  AND TABLE_NAME = 'fact_possession'
ORDER BY ORDINAL_POSITION;





USE trader_ops;

CREATE TABLE IF NOT EXISTS scenario (
    scenario_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    session_id BIGINT UNSIGNED NOT NULL,
    target_team_id BIGINT NOT NULL,
    scenario_name VARCHAR(120) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_scenario_session
        FOREIGN KEY (session_id) REFERENCES replay_session (session_id)
) ENGINE = InnoDB;

CREATE TABLE IF NOT EXISTS scenario_version (
    scenario_version_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    scenario_id BIGINT UNSIGNED NOT NULL,
    version_no INT UNSIGNED NOT NULL,
    fg3_weight DECIMAL(8,4) NOT NULL DEFAULT 1.0000,
    fg2_weight DECIMAL(8,4) NOT NULL DEFAULT 1.0000,
    turnover_weight DECIMAL(8,4) NOT NULL DEFAULT 1.0000,
    pace_weight DECIMAL(8,4) NOT NULL DEFAULT 1.0000,
    ft_weight DECIMAL(8,4) NOT NULL DEFAULT 1.0000,
    reason TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_scenario_version (scenario_id, version_no),
    CONSTRAINT fk_version_scenario
        FOREIGN KEY (scenario_id) REFERENCES scenario (scenario_id)
) ENGINE = InnoDB;

CREATE TABLE IF NOT EXISTS scenario_activation (
    activation_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    scenario_version_id BIGINT UNSIGNED NOT NULL,
    requested_by VARCHAR(100) NOT NULL,
    requested_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    requested_expiry VARCHAR(100) NOT NULL,
    effective_from_checkpoint_id BIGINT UNSIGNED DEFAULT NULL,
    effective_until_checkpoint_id BIGINT UNSIGNED DEFAULT NULL,
    status ENUM('pending', 'active', 'withdrawn', 'replaced', 'expired')
        NOT NULL DEFAULT 'pending',
    ended_at TIMESTAMP(6) NULL DEFAULT NULL,
    end_reason VARCHAR(255) DEFAULT NULL,

    PRIMARY KEY (activation_id),
    KEY fk_activation_version (scenario_version_id),
    KEY fk_activation_start (effective_from_checkpoint_id),
    KEY fk_activation_end (effective_until_checkpoint_id),

    CONSTRAINT fk_activation_version FOREIGN KEY (scenario_version_id)
        REFERENCES scenario_version (scenario_version_id),
    CONSTRAINT fk_activation_start FOREIGN KEY (effective_from_checkpoint_id)
        REFERENCES session_checkpoint (checkpoint_id),
    CONSTRAINT fk_activation_end FOREIGN KEY (effective_until_checkpoint_id)
        REFERENCES session_checkpoint (checkpoint_id),

    CONSTRAINT chk_activation_state CHECK (
        (status = 'pending'
            AND effective_from_checkpoint_id IS NULL
            AND effective_until_checkpoint_id IS NULL
            AND ended_at IS NULL)
        OR
        (status = 'active'
            AND effective_from_checkpoint_id IS NOT NULL
            AND effective_until_checkpoint_id IS NULL
            AND ended_at IS NULL)
        OR
        (status IN ('withdrawn', 'replaced', 'expired')
            AND ended_at IS NOT NULL
            AND (
                (effective_from_checkpoint_id IS NULL
                    AND effective_until_checkpoint_id IS NULL)
                OR
                (effective_from_checkpoint_id IS NOT NULL
                    AND effective_until_checkpoint_id IS NOT NULL)
            ))
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


SHOW TABLES FROM trader_ops;



USE trader_ops;
START TRANSACTION;

-- Select a game and its offensive team from the historical warehouse.
SET @game_id = NULL, @team_id = NULL;

SELECT game_id, offense_team_id
INTO @game_id, @team_id
FROM nba_sim_dw.fact_possession
WHERE game_id = '0029600012'
  AND offense_team_id IS NOT NULL
ORDER BY period_no, start_event, rule_version
LIMIT 1;

-- Create a replay session and a scenario for the selected team.
INSERT INTO replay_session (game_id)
SELECT @game_id WHERE @game_id IS NOT NULL;

SET @session_id = IF(ROW_COUNT() = 1, LAST_INSERT_ID(), NULL);

INSERT INTO scenario (session_id, target_team_id, scenario_name)
SELECT @session_id, @team_id, 'Test: more three-point attempts'
WHERE @session_id IS NOT NULL;

SET @scenario_id = IF(ROW_COUNT() = 1, LAST_INSERT_ID(), NULL);

-- Save two versions of the same scenario.
INSERT INTO scenario_version (scenario_id, version_no, fg3_weight, reason)
SELECT @scenario_id, 1, 1.1000, 'Initial adjustment'
WHERE @scenario_id IS NOT NULL;

INSERT INTO scenario_version (scenario_id, version_no, fg3_weight, reason)
SELECT @scenario_id, 2, 1.2000, 'Increased adjustment'
WHERE @scenario_id IS NOT NULL;

-- Verify both versions before rolling back the test.
SELECT r.game_id, s.scenario_id, v.version_no, v.fg3_weight, v.reason
FROM scenario_version AS v
JOIN scenario AS s ON s.scenario_id = v.scenario_id
JOIN replay_session AS r ON r.session_id = s.session_id
WHERE s.scenario_id = @scenario_id
ORDER BY v.version_no;

ROLLBACK;


SHOW CREATE TABLE trader_ops.scenario_activation;