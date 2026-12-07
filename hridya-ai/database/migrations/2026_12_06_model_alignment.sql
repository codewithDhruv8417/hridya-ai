-- ============================================================================
-- HRIDAYA AI - MIGRATION 2026-12-06: align deployed schema with models.py
-- ============================================================================
-- Verified against the live instance: TiDB Cloud Serverless 8.5.3
-- (tables: users, therapists, appointments, screenings, chat_messages).
--
-- Why this file exists
--   database/schema.sql describes a DIFFERENT shape (users.user_id/full_name/
--   password_hash, bookings, chat_sessions, ml_screenings, ...) than the
--   SQLAlchemy models the API actually queries. The deployed database already
--   matches models.py, so schema.sql should be treated as a design document,
--   not as something to re-run.
--
--   Only two additions are genuinely missing. Everything below is additive
--   (no column is dropped or renamed) so it is safe to run on a live database.
--
-- How to run
--   Paste this into the TiDB Cloud SQL editor (or `mysql -h ... < this file`)
--   BEFORE deploying the updated backend, because models.py now references
--   these columns.
-- ============================================================================

USE hridaya_db;

-- ---------------------------------------------------------------------------
-- 1. appointments.status
--    The API now persists the appointment state instead of hardcoding
--    "confirmed" in every response.
-- ---------------------------------------------------------------------------
ALTER TABLE `appointments`
    ADD COLUMN `status` VARCHAR(20) NOT NULL DEFAULT 'confirmed'
    AFTER `share_screening`;

-- ---------------------------------------------------------------------------
-- 2. screenings.max_score / risk_level / result_state
--    /api/screening/submit returns these three values; without the columns the
--    screening history could not be stored (and the endpoint stored nothing
--    at all - see the note in main.py).
-- ---------------------------------------------------------------------------
ALTER TABLE `screenings`
    ADD COLUMN `max_score` INT NULL DEFAULT 15 AFTER `total_score`,
    ADD COLUMN `risk_level` VARCHAR(20) NULL AFTER `severity`,
    ADD COLUMN `result_state` VARCHAR(20) NULL AFTER `risk_level`;

-- ---------------------------------------------------------------------------
-- 3. Referential integrity (recommended, not required by the current code)
--    The deployed tables have no foreign keys, so deleting a user leaves
--    orphaned appointments/screenings/chat rows. user_id stays nullable so
--    ON DELETE SET NULL keeps the history usable.
--    Skip this block if you plan to delete users and want hard deletes.
-- ---------------------------------------------------------------------------
ALTER TABLE `appointments`
    ADD CONSTRAINT `fk_appointments_user`
    FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE SET NULL;

ALTER TABLE `screenings`
    ADD CONSTRAINT `fk_screenings_user`
    FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE SET NULL;

ALTER TABLE `chat_messages`
    ADD CONSTRAINT `fk_chat_messages_user`
    FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE SET NULL;

-- ---------------------------------------------------------------------------
-- 4. Optional hardening (uncomment after checking for NULL/duplicate rows)
-- ---------------------------------------------------------------------------
-- users.mobile is UNIQUE but NULLABLE today; a verified login identity should
-- not be blank.
-- ALTER TABLE `users` MODIFY `mobile` VARCHAR(20) NOT NULL;
--
-- therapists table exists but the API serves a hardcoded list from main.py.
-- Either populate this table and read from it, or drop it to avoid confusion.
