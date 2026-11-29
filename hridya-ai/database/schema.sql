-- ============================================================================
-- HRIDAYA AI (हृदय) - DATABASE SCHEMA (schema.sql)
-- ============================================================================

CREATE DATABASE IF NOT EXISTS hridaya_db
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE hridaya_db;
SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS `users` (
    `user_id` INT NOT NULL AUTO_INCREMENT,
    `full_name` VARCHAR(100) NOT NULL,
    `mobile` VARCHAR(15) NOT NULL,
    `email` VARCHAR(150) NULL DEFAULT NULL,
    `password_hash` VARCHAR(255) NOT NULL,
    `role` ENUM('patient', 'therapist', 'admin') NOT NULL DEFAULT 'patient',
    `license_no` VARCHAR(100) NULL DEFAULT NULL,
    `preferred_language` VARCHAR(10) NOT NULL DEFAULT 'hi',
    `account_status` ENUM('active', 'inactive', 'blocked') NOT NULL DEFAULT 'active',
    `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`user_id`),
    UNIQUE KEY `uq_users_mobile` (`mobile`),
    UNIQUE KEY `uq_users_email` (`email`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `therapists` (
    `therapist_id` INT NOT NULL AUTO_INCREMENT,
    `user_id` INT NULL DEFAULT NULL,
    `name` VARCHAR(150) NOT NULL,
    `credentials` VARCHAR(150) NULL,
    `role_title` VARCHAR(150) NULL,
    `experience` VARCHAR(100) NULL,
    `category` ENUM('student', 'mood', 'relationships') NOT NULL,
    `rating` DECIMAL(2, 1) NOT NULL DEFAULT 5.0,
    `review_count` INT NOT NULL DEFAULT 0,
    `languages` JSON NOT NULL,
    `specialties` JSON NOT NULL,
    `formats` JSON NOT NULL,
    `fee` INT NOT NULL,
    `student_offer` VARCHAR(200) NULL,
    `initials` VARCHAR(5) NULL,
    `next_slot` VARCHAR(100) NULL,
    `is_verified` TINYINT(1) NOT NULL DEFAULT 1,
    `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`therapist_id`),
    KEY `idx_therapists_category` (`category`),
    CONSTRAINT `fk_therapists_user`
        FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `bookings` (
    `booking_id` INT NOT NULL AUTO_INCREMENT,
    `user_id` INT NULL DEFAULT NULL,
    `therapist_id` INT NOT NULL,
    `therapist_name` VARCHAR(150) NOT NULL,
    `slot` VARCHAR(100) NOT NULL,
    `share_screening` TINYINT(1) NOT NULL DEFAULT 0,
    `status` ENUM('confirmed', 'completed', 'cancelled') NOT NULL DEFAULT 'confirmed',
    `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`booking_id`),
    KEY `idx_bookings_user` (`user_id`),
    KEY `idx_bookings_therapist` (`therapist_id`),
    CONSTRAINT `fk_bookings_user`
        FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE SET NULL,
    CONSTRAINT `fk_bookings_therapist`
        FOREIGN KEY (`therapist_id`) REFERENCES `therapists` (`therapist_id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `screenings` (
    `screening_id` INT NOT NULL AUTO_INCREMENT,
    `user_id` INT NULL DEFAULT NULL,
    `answers` JSON NOT NULL,
    `total_score` INT NOT NULL,
    `max_score` INT NOT NULL DEFAULT 15,
    `wellness_score` INT NOT NULL,
    `severity` VARCHAR(100) NOT NULL,
    `risk_level` ENUM('minimal', 'moderate', 'severe') NOT NULL,
    `result_state` ENUM('self-care', 'therapist', 'urgent') NOT NULL,
    `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`screening_id`),
    KEY `idx_screenings_user` (`user_id`),
    KEY `idx_screenings_risk` (`risk_level`),
    CONSTRAINT `fk_screenings_user`
        FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `model_versions` (
    `model_id` INT NOT NULL AUTO_INCREMENT,
    `model_name` VARCHAR(150) NOT NULL,
    `model_version` VARCHAR(50) NOT NULL,
    `algorithm` VARCHAR(100) NOT NULL,
    `accuracy` DECIMAL(5, 2) NOT NULL,
    `model_path` VARCHAR(500) NOT NULL,
    `is_active` TINYINT(1) NOT NULL DEFAULT 1,
    `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`model_id`),
    UNIQUE KEY `uq_model_name_version` (`model_name`, `model_version`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `ml_screenings` (
    `ml_screening_id` INT NOT NULL AUTO_INCREMENT,
    `user_id` INT NULL DEFAULT NULL,
    `model_id` INT NOT NULL,
    `family_history` TINYINT NOT NULL,
    `work_study_hours` FLOAT NOT NULL,
    `academic_pressure` FLOAT NOT NULL,
    `dietary_habits` INT NOT NULL,
    `work_pressure` FLOAT NOT NULL,
    `sleep_duration` FLOAT NOT NULL,
    `financial_stress` FLOAT NOT NULL,
    `study_satisfaction` FLOAT NOT NULL,
    `cgpa` FLOAT NOT NULL,
    `job_satisfaction` FLOAT NOT NULL,
    `gender` INT NOT NULL,
    `working_or_student` TINYINT NOT NULL,
    `age` FLOAT NOT NULL,
    `city` INT NOT NULL,
    `profession` INT NOT NULL,
    `suicidal_thoughts` TINYINT NOT NULL,
    `degree` INT NOT NULL,
    `prediction` INT NOT NULL,
    `risk_probability` DECIMAL(5, 4) NOT NULL,
    `severity` VARCHAR(100) NOT NULL,
    `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`ml_screening_id`),
    KEY `idx_ml_screenings_user` (`user_id`),
    KEY `idx_ml_screenings_model` (`model_id`),
    CONSTRAINT `fk_ml_screenings_user`
        FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE SET NULL,
    CONSTRAINT `fk_ml_screenings_model`
        FOREIGN KEY (`model_id`) REFERENCES `model_versions` (`model_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `chat_sessions` (
    `chat_session_id` INT NOT NULL AUTO_INCREMENT,
    `user_id` INT NULL DEFAULT NULL,
    `language` VARCHAR(10) NOT NULL DEFAULT 'hi',
    `started_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `ended_at` TIMESTAMP NULL DEFAULT NULL,
    `status` ENUM('active', 'closed') NOT NULL DEFAULT 'active',
    PRIMARY KEY (`chat_session_id`),
    KEY `idx_chat_sessions_user` (`user_id`),
    CONSTRAINT `fk_chat_sessions_user`
        FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `chat_messages` (
    `message_id` INT NOT NULL AUTO_INCREMENT,
    `chat_session_id` INT NOT NULL,
    `user_id` INT NULL DEFAULT NULL,
    `sender` ENUM('user', 'assistant') NOT NULL,
    `language` VARCHAR(10) NOT NULL DEFAULT 'hi',
    `message_text` TEXT NOT NULL,
    `is_crisis` TINYINT(1) NOT NULL DEFAULT 0,
    `sent_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`message_id`),
    KEY `idx_chat_messages_session` (`chat_session_id`),
    KEY `idx_chat_messages_crisis` (`is_crisis`),
    CONSTRAINT `fk_chat_messages_session`
        FOREIGN KEY (`chat_session_id`) REFERENCES `chat_sessions` (`chat_session_id`) ON DELETE CASCADE,
    CONSTRAINT `fk_chat_messages_user`
        FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SHOW TABLES;