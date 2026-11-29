-- ============================================================================
-- HRIDAYA AI (हृदय) - IDEMPOTENT SAMPLE SEED DATA (TiDB / MySQL)
-- ============================================================================

USE hridaya_db;
SET NAMES utf8mb4;

-- 1. Users
INSERT INTO `users` (
    `user_id`, `full_name`, `mobile`, `email`, `password_hash`,
    `role`, `license_no`, `preferred_language`, `account_status`
) VALUES
(1, 'Aarav Sharma', '9876543210', 'aarav.sharma@example.com', '$2b$12$demo_hash_aarav', 'patient', NULL, 'hi', 'active'),
(2, 'Priya Verma', '9876543211', 'priya.verma@example.com', '$2b$12$demo_hash_priya', 'patient', NULL, 'en', 'active'),
(3, 'Rohan Mehta', '9876543212', NULL, '$2b$12$demo_hash_rohan', 'patient', NULL, 'hi', 'active'),
(4, 'Dr. Ananya Sharma', '9876543213', 'ananya.sharma@hridaya.org', '$2b$12$demo_hash_ananya', 'therapist', 'RCI/PSY/2017/1042', 'hi', 'active'),
(5, 'Dr. Vikramaditya Rao', '9876543214', 'vikram.rao@hridaya.org', '$2b$12$demo_hash_vikram', 'therapist', 'RCI/PSY/2014/0819', 'en', 'active'),
(6, 'Meera Deshmukh', '9876543215', 'meera.deshmukh@hridaya.org', '$2b$12$demo_hash_meera', 'therapist', 'RCI/COU/2019/2231', 'mr', 'active'),
(7, 'Hridaya Admin', '9000000000', 'admin@hridaya.org', '$2b$12$demo_hash_admin', 'admin', NULL, 'en', 'active')
ON DUPLICATE KEY UPDATE
    `full_name` = VALUES(`full_name`),
    `email` = VALUES(`email`),
    `password_hash` = VALUES(`password_hash`),
    `role` = VALUES(`role`),
    `license_no` = VALUES(`license_no`),
    `preferred_language` = VALUES(`preferred_language`),
    `account_status` = VALUES(`account_status`);

-- 2. Therapists
INSERT INTO `therapists` (
    `therapist_id`, `user_id`, `name`, `credentials`, `role_title`, `experience`,
    `category`, `rating`, `review_count`, `languages`, `specialties`, `formats`,
    `fee`, `student_offer`, `initials`, `next_slot`, `is_verified`
) VALUES
(
    1, 4,
    'डॉ. अनन्या शर्मा (Dr. Ananya Sharma)',
    'Ph.D., M.Phil (NIMHANS)',
    'Consultant Clinical Psychologist',
    '9+ Years Clinical Practice',
    'student', 4.9, 138,
    '["हिन्दी (Hindi)", "English"]',
    '["Student Exam Anxiety", "Academic Burnout", "Cognitive Behavioral Therapy (CBT)"]',
    '["Secure Video Call", "Audio Telehealth"]',
    750,
    'Student Sliding-Scale Subsidy Available',
    'AS',
    'Available Today, 4:00 PM',
    1
),
(
    2, 5,
    'डॉ. विक्रमादित्य राव (Dr. Vikramaditya Rao)',
    'Psy.D., Licensed Psychotherapist',
    'Senior Neuropsychologist',
    '12+ Years Experience',
    'mood', 5.0, 220,
    '["English", "हिन्दी (Hindi)", "ಕನ್ನಡ (Kannada)"]',
    '["Depressive Episodes", "Mindfulness (MBSR)", "Sleep & Somatic Health"]',
    '["Secure Video Call", "Confidential Chat"]',
    900,
    'Campus Health Plan Accepted',
    'VR',
    'Available Tomorrow, 11:30 AM',
    1
),
(
    3, 6,
    'मीरा देशमुख (Meera Deshmukh, LMFT)',
    'M.Sc. Counseling Psychology, RCI Registered',
    'Counseling Psychologist & Family Specialist',
    '7+ Years Experience',
    'relationships', 4.9, 105,
    '["हिन्दी (Hindi)", "मराठी (Marathi)", "English"]',
    '["Young Adult Transitions", "Interpersonal Conflict", "Acceptance & Commitment (ACT)"]',
    '["Secure Video Call", "Audio Telehealth"]',
    700,
    'First Session 40% Off for Students',
    'MD',
    'Available Thursday, 2:00 PM',
    1
)
ON DUPLICATE KEY UPDATE
    `user_id` = VALUES(`user_id`),
    `name` = VALUES(`name`),
    `credentials` = VALUES(`credentials`),
    `role_title` = VALUES(`role_title`),
    `experience` = VALUES(`experience`),
    `category` = VALUES(`category`),
    `rating` = VALUES(`rating`),
    `review_count` = VALUES(`review_count`),
    `languages` = VALUES(`languages`),
    `specialties` = VALUES(`specialties`),
    `formats` = VALUES(`formats`),
    `fee` = VALUES(`fee`),
    `student_offer` = VALUES(`student_offer`),
    `initials` = VALUES(`initials`),
    `next_slot` = VALUES(`next_slot`),
    `is_verified` = VALUES(`is_verified`);

-- 3. Model Versions
INSERT INTO `model_versions` (
    `model_id`, `model_name`, `model_version`, `algorithm`, `accuracy`, `model_path`, `is_active`
) VALUES
(1, 'Hridaya-RF-Baseline', 'v1.0', 'RandomForestClassifier', 91.69, 'ml/models/hridya_rf_baseline.joblib', 0),
(2, 'Hridaya-XGBoost-Screening', 'v1.0', 'XGBClassifier', 91.95, 'ml/models/hridya_screening_model.joblib', 1)
ON DUPLICATE KEY UPDATE
    `model_name` = VALUES(`model_name`),
    `model_version` = VALUES(`model_version`),
    `algorithm` = VALUES(`algorithm`),
    `accuracy` = VALUES(`accuracy`),
    `model_path` = VALUES(`model_path`),
    `is_active` = VALUES(`is_active`);

-- 4. Bookings
INSERT INTO `bookings` (
    `booking_id`, `user_id`, `therapist_id`, `therapist_name`, `slot`, `share_screening`, `status`
) VALUES
(1, 1, 1, 'डॉ. अनन्या शर्मा (Dr. Ananya Sharma)', 'Today, 4:00 PM', 1, 'confirmed'),
(2, 2, 2, 'डॉ. विक्रमादित्य राव (Dr. Vikramaditya Rao)', 'Tomorrow, 11:30 AM', 1, 'confirmed'),
(3, 3, 3, 'मीरा देशमुख (Meera Deshmukh, LMFT)', 'Friday, 2:00 PM', 0, 'completed')
ON DUPLICATE KEY UPDATE
    `user_id` = VALUES(`user_id`),
    `therapist_id` = VALUES(`therapist_id`),
    `therapist_name` = VALUES(`therapist_name`),
    `slot` = VALUES(`slot`),
    `share_screening` = VALUES(`share_screening`),
    `status` = VALUES(`status`);

-- 5. Questionnaire Screenings
INSERT INTO `screenings` (
    `screening_id`, `user_id`, `answers`, `total_score`, `max_score`,
    `wellness_score`, `severity`, `risk_level`, `result_state`
) VALUES
(1, 1, '[1, 2, 2, 1, 1]', 7, 15, 53, 'Moderate Stress Indication', 'moderate', 'therapist'),
(2, 2, '[3, 2, 3, 2, 2]', 12, 15, 20, 'Elevated Strain (Support Needed)', 'severe', 'urgent'),
(3, NULL, '[0, 1, 1, 0, 1]', 3, 15, 80, 'Minimal to Mild Strain', 'minimal', 'self-care')
ON DUPLICATE KEY UPDATE
    `user_id` = VALUES(`user_id`),
    `answers` = VALUES(`answers`),
    `total_score` = VALUES(`total_score`),
    `max_score` = VALUES(`max_score`),
    `wellness_score` = VALUES(`wellness_score`),
    `severity` = VALUES(`severity`),
    `risk_level` = VALUES(`risk_level`),
    `result_state` = VALUES(`result_state`);

-- 6. ML Screenings
INSERT INTO `ml_screenings` (
    `ml_screening_id`, `user_id`, `model_id`,
    `family_history`, `work_study_hours`, `academic_pressure`, `dietary_habits`,
    `work_pressure`, `sleep_duration`, `financial_stress`, `study_satisfaction`,
    `cgpa`, `job_satisfaction`, `gender`, `working_or_student`, `age`,
    `city`, `profession`, `suicidal_thoughts`, `degree`,
    `prediction`, `risk_probability`, `severity`
) VALUES
(1, 1, 2, 0, 9.0, 4.0, 1, 0.0, 5.5, 3.0, 2.0, 7.8, 0.0, 1, 1, 21.0, 12, 3, 0, 4, 1, 0.5840, 'Moderate Stress Indication'),
(2, 2, 2, 1, 11.0, 5.0, 2, 0.0, 4.0, 4.0, 1.0, 6.9, 0.0, 0, 1, 20.0, 5, 3, 1, 4, 1, 0.8420, 'Elevated Strain (Support Needed)')
ON DUPLICATE KEY UPDATE
    `user_id` = VALUES(`user_id`),
    `model_id` = VALUES(`model_id`),
    `family_history` = VALUES(`family_history`),
    `work_study_hours` = VALUES(`work_study_hours`),
    `academic_pressure` = VALUES(`academic_pressure`),
    `dietary_habits` = VALUES(`dietary_habits`),
    `work_pressure` = VALUES(`work_pressure`),
    `sleep_duration` = VALUES(`sleep_duration`),
    `financial_stress` = VALUES(`financial_stress`),
    `study_satisfaction` = VALUES(`study_satisfaction`),
    `cgpa` = VALUES(`cgpa`),
    `job_satisfaction` = VALUES(`job_satisfaction`),
    `gender` = VALUES(`gender`),
    `working_or_student` = VALUES(`working_or_student`),
    `age` = VALUES(`age`),
    `city` = VALUES(`city`),
    `profession` = VALUES(`profession`),
    `suicidal_thoughts` = VALUES(`suicidal_thoughts`),
    `degree` = VALUES(`degree`),
    `prediction` = VALUES(`prediction`),
    `risk_probability` = VALUES(`risk_probability`),
    `severity` = VALUES(`severity`);

-- 7. Chat Sessions
INSERT INTO `chat_sessions` (
    `chat_session_id`, `user_id`, `language`, `started_at`, `ended_at`, `status`
) VALUES
(1, 1, 'hi', '2026-11-26 19:10:00', NULL, 'active'),
(2, NULL, 'en', '2026-11-27 22:15:00', '2026-11-27 22:30:00', 'closed')
ON DUPLICATE KEY UPDATE
    `user_id` = VALUES(`user_id`),
    `language` = VALUES(`language`),
    `started_at` = VALUES(`started_at`),
    `ended_at` = VALUES(`ended_at`),
    `status` = VALUES(`status`);

-- 8. Chat Messages
INSERT INTO `chat_messages` (
    `message_id`, `chat_session_id`, `user_id`, `sender`,
    `language`, `message_text`, `is_crisis`, `sent_at`
) VALUES
(1, 1, 1, 'user', 'hi', 'परीक्षा के तनाव से बहुत घबराहट हो रही है और नींद भी नहीं आती।', 0, '2026-11-26 19:10:12'),
(2, 1, 1, 'assistant', 'hi', 'नींद की कमी मन और मस्तिष्क को और थका देती है। क्या आप 4-7-8 शांत सांस लेने की तकनीक आजमाना चाहेंगे, या हम एक छोटा तनाव मूल्यांकन करें?', 0, '2026-11-26 19:10:15'),
(3, 2, NULL, 'user', 'en', 'I feel completely overwhelmed and hopeless right now.', 1, '2026-11-27 22:15:08'),
(4, 2, NULL, 'assistant', 'en', 'I hear you with complete empathy, and your emotions are valid. Would you like us to do a 2-minute wellness screening to chart your next steps?', 0, '2026-11-27 22:15:11')
ON DUPLICATE KEY UPDATE
    `chat_session_id` = VALUES(`chat_session_id`),
    `user_id` = VALUES(`user_id`),
    `sender` = VALUES(`sender`),
    `language` = VALUES(`language`),
    `message_text` = VALUES(`message_text`),
    `is_crisis` = VALUES(`is_crisis`),
    `sent_at` = VALUES(`sent_at`);