-- ============================================================================
-- HRIDAYA AI (हृदय) - APPLICATION & ANALYTICAL QUERIES (queries.sql)
-- ============================================================================

USE hridaya_db;

-- ============================================================================
-- 1. AUTHENTICATION & USER MANAGEMENT
-- ============================================================================

-- Q1: Login ke liye mobile number se active user fetch karna (POST /auth/login)
SELECT
    user_id,
    full_name,
    mobile,
    role,
    license_no,
    preferred_language,
    account_status
FROM users
WHERE mobile = '9876543210'
  AND account_status = 'active';

-- Q2: Role ke hisaab se total registered accounts count karna (patient, therapist, admin)
SELECT
    role,
    COUNT(*) AS total_accounts
FROM users
GROUP BY role;

-- ============================================================================
-- 2. THERAPIST DIRECTORY & BOOKINGS
-- ============================================================================

-- Q3: Sabhi verified therapists ki list (rating aur review count ke hisaab se)
SELECT
    therapist_id,
    name,
    credentials,
    role_title,
    experience,
    category,
    rating,
    review_count,
    languages,
    specialties,
    formats,
    fee,
    student_offer,
    next_slot
FROM therapists
WHERE is_verified = 1
ORDER BY rating DESC, review_count DESC;

-- Q4: Confirmed bookings with patient details aur intake consent status
SELECT
    b.booking_id,
    COALESCE(u.full_name, 'Guest User') AS patient_name,
    u.mobile AS patient_mobile,
    t.name AS therapist_name,
    t.category,
    b.slot,
    b.share_screening,
    b.status,
    b.created_at
FROM bookings b
JOIN therapists t ON b.therapist_id = t.therapist_id
LEFT JOIN users u ON b.user_id = u.user_id
WHERE b.status = 'confirmed'
ORDER BY b.created_at DESC;

-- ============================================================================
-- 3. QUIZ SCREENINGS & URGENT TRIAGE
-- ============================================================================

-- Q5: Urgent / High-strain quiz screenings identify karna
SELECT
    s.screening_id,
    COALESCE(u.full_name, 'Anonymous') AS user_name,
    u.mobile,
    s.total_score,
    s.wellness_score,
    s.severity,
    s.result_state,
    s.created_at
FROM screenings s
LEFT JOIN users u ON s.user_id = u.user_id
WHERE s.result_state = 'urgent'
ORDER BY s.created_at DESC;

-- Q6: Screening results ka care pathways ke hisaab se breakdown
SELECT
    result_state,
    risk_level,
    COUNT(*) AS total_screenings,
    ROUND(AVG(wellness_score), 1) AS avg_wellness_score
FROM screenings
GROUP BY result_state, risk_level
ORDER BY total_screenings DESC;

-- ============================================================================
-- 4. XGBOOST ML SCREENINGS & MODEL TRACKING
-- ============================================================================

-- Q7: High-risk ML predictions (risk_probability >= 0.70) key stressors ke saath
SELECT
    m.ml_screening_id,
    COALESCE(u.full_name, 'Anonymous') AS user_name,
    mv.model_name,
    mv.model_version,
    m.age,
    m.academic_pressure,
    m.financial_stress,
    m.sleep_duration,
    m.suicidal_thoughts,
    m.prediction,
    m.risk_probability,
    m.severity,
    m.created_at
FROM ml_screenings m
JOIN model_versions mv ON m.model_id = mv.model_id
LEFT JOIN users u ON m.user_id = u.user_id
WHERE m.risk_probability >= 0.70
ORDER BY m.risk_probability DESC;

-- Q8: ML model usage aur average predicted risk probability evaluate karna
SELECT
    mv.model_name,
    mv.model_version,
    mv.algorithm,
    mv.accuracy AS validation_accuracy,
    mv.is_active,
    COUNT(m.ml_screening_id) AS total_predictions,
    ROUND(AVG(m.risk_probability), 4) AS avg_risk_probability
FROM model_versions mv
LEFT JOIN ml_screenings m ON mv.model_id = m.model_id
GROUP BY mv.model_id, mv.model_name, mv.model_version, mv.algorithm, mv.accuracy, mv.is_active;

-- ============================================================================
-- 5. NURSE ANANYA CHAT SESSIONS & CRISIS ALERTS
-- ============================================================================

-- Q9: Chat session 1 ki poori chronological conversation dekhna
SELECT
    cs.chat_session_id,
    cs.language,
    cm.sender,
    cm.message_text,
    cm.is_crisis,
    cm.sent_at
FROM chat_messages cm
JOIN chat_sessions cs ON cm.chat_session_id = cs.chat_session_id
WHERE cs.chat_session_id = 1
ORDER BY cm.sent_at ASC;

-- Q10: Crisis-flagged messages monitor karna
SELECT
    cm.message_id,
    cs.chat_session_id,
    COALESCE(u.full_name, 'Anonymous') AS user_name,
    u.mobile,
    cm.language,
    cm.message_text,
    cm.sent_at
FROM chat_messages cm
JOIN chat_sessions cs ON cm.chat_session_id = cs.chat_session_id
LEFT JOIN users u ON cm.user_id = u.user_id
WHERE cm.is_crisis = 1
ORDER BY cm.sent_at DESC;