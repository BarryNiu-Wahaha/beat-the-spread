-- Create the operational OLTP schema for replay sessions and Trader scenarios.
-- Run once or rerun safely in MySQL 8 from an account allowed to create this schema.

CREATE DATABASE IF NOT EXISTS trader_ops
    CHARACTER SET utf8mb4;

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
    activation_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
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
) ENGINE = InnoDB;
