USE trader_ops;

-- Store the starting conditions shared by both runs.
CREATE TABLE IF NOT EXISTS simulation_comparison (
    comparison_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    checkpoint_id BIGINT UNSIGNED NOT NULL,
    model_version VARCHAR(64) NOT NULL,
    random_seed BIGINT UNSIGNED NOT NULL,
    simulation_count INT UNSIGNED NOT NULL,
    requested_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),

    CONSTRAINT fk_comparison_checkpoint
        FOREIGN KEY (checkpoint_id)
        REFERENCES session_checkpoint (checkpoint_id),

    CONSTRAINT chk_comparison_count
        CHECK (simulation_count > 0)
) ENGINE = InnoDB;

-- Track the baseline and adjusted runs separately.
CREATE TABLE IF NOT EXISTS simulation_run (
    run_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    comparison_id BIGINT UNSIGNED NOT NULL,
    run_type ENUM('baseline', 'adjusted') NOT NULL,
    status ENUM('queued', 'running', 'completed', 'failed')
        NOT NULL DEFAULT 'queued',
    started_at DATETIME(6) NULL,
    finished_at DATETIME(6) NULL,

    UNIQUE KEY uq_comparison_run_type (comparison_id, run_type),

    CONSTRAINT fk_run_comparison
        FOREIGN KEY (comparison_id)
        REFERENCES simulation_comparison (comparison_id)
) ENGINE = InnoDB;

-- Record the exact scenario versions used by an adjusted run.
CREATE TABLE IF NOT EXISTS run_adjustment (
    run_id BIGINT UNSIGNED NOT NULL,
    scenario_version_id BIGINT UNSIGNED NOT NULL,

    PRIMARY KEY (run_id, scenario_version_id),

    CONSTRAINT fk_adjustment_run
        FOREIGN KEY (run_id)
        REFERENCES simulation_run (run_id),

    CONSTRAINT fk_adjustment_version
        FOREIGN KEY (scenario_version_id)
        REFERENCES scenario_version (scenario_version_id)
) ENGINE = InnoDB;

SHOW TABLES FROM trader_ops;


USE trader_ops;
START TRANSACTION;

-- Load one historical possession.
SET @game = NULL, @period = NULL, @event = NULL, @rule = NULL, @team = NULL;

SELECT game_id, period_no, start_event, rule_version, offense_team_id
INTO @game, @period, @event, @rule, @team
FROM nba_sim_dw.fact_possession
WHERE game_id = '0029600012'
  AND offense_team_id IS NOT NULL
ORDER BY period_no, start_event, rule_version
LIMIT 1;

-- Create a replay session and checkpoint.
INSERT INTO replay_session (game_id)
VALUES (@game);
SET @sid = LAST_INSERT_ID();

INSERT INTO session_checkpoint (session_id, period_no, start_event, rule_version)
VALUES (@sid, @period, @event, @rule);
SET @cp = LAST_INSERT_ID();

-- Save the version to compare against the baseline.
INSERT INTO scenario (session_id, target_team_id, scenario_name)
VALUES (@sid, @team, 'Comparison test');
SET @sc = LAST_INSERT_ID();

INSERT INTO scenario_version (scenario_id, version_no, fg3_weight, reason)
VALUES (@sc, 1, 1.1000, 'Increase three-point weight');
SET @ver = LAST_INSERT_ID();

-- Queue two runs at the same checkpoint.
INSERT INTO simulation_comparison
    (checkpoint_id, model_version, random_seed, simulation_count)
VALUES (@cp, 'demo-v1', 42, 1000);
SET @cmp = LAST_INSERT_ID();

INSERT INTO simulation_run (comparison_id, run_type)
VALUES (@cmp, 'baseline'), (@cmp, 'adjusted');

-- Link the saved version to the adjusted run.
INSERT INTO run_adjustment (run_id, scenario_version_id)
SELECT run_id, @ver
FROM simulation_run
WHERE comparison_id = @cmp AND run_type = 'adjusted';

-- Verify both runs before rolling back.
SELECT r.comparison_id, c.checkpoint_id, r.run_type, r.status,
       v.version_no, v.fg3_weight
FROM simulation_run AS r
JOIN simulation_comparison AS c ON c.comparison_id = r.comparison_id
LEFT JOIN run_adjustment AS a ON a.run_id = r.run_id
LEFT JOIN scenario_version AS v ON v.scenario_version_id = a.scenario_version_id
WHERE r.comparison_id = @cmp
ORDER BY r.run_type;

ROLLBACK;