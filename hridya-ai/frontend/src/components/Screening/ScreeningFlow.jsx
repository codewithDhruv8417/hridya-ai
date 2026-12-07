import { useState } from 'react';
import ScreeningResult from './ScreeningResult';
import { ArrowLeftIcon, ShieldCheckIcon } from '../Icons';
import { api } from '../../api';

export default function ScreeningFlow({
  onNavigateToAssistant,
  onNavigateToTherapists,
  onOpenAuth
}) {
  const [currentQuestionIndex, setCurrentQuestionIndex] = useState(0);
  const [answers, setAnswers] = useState({});
  const [isCompleted, setIsCompleted] = useState(false);
  const [result, setResult] = useState(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState('');

  // Five screening questions. This is a self-awareness tool, not a diagnosis.
  const questions = [
    {
      id: 1,
      category: 'Mood & Emotional Energy',
      promptEn: 'Over the past two weeks, how often have you felt little interest, pleasure, or motivation in doing everyday activities?',
      promptHi: 'पिछले दो सप्ताह में, आपको कितनी बार ऐसा महसूस हुआ कि किसी काम में मन या खुशी नहीं लग रही है?',
      options: [
        { labelEn: 'Not at all', labelHi: 'बिलकुल नहीं', score: 0 },
        { labelEn: 'Several days', labelHi: 'कई दिन', score: 1 },
        { labelEn: 'More than half the days', labelHi: 'आधे से अधिक दिन', score: 2 },
        { labelEn: 'Nearly every day', labelHi: 'लगभग हर दिन', score: 3 }
      ]
    },
    {
      id: 2,
      category: 'Anxiety & Cognitive Overdrive',
      promptEn: 'How frequently have you experienced persistent nervousness, worry, or feeling unable to stop your thoughts from racing?',
      promptHi: 'कितनी बार आपने लगातार चिंता, घबराहट, या विचारों को शांत न कर पाने का अनुभव किया है?',
      options: [
        { labelEn: 'Not at all', labelHi: 'बिलकुल नहीं', score: 0 },
        { labelEn: 'Several days', labelHi: 'कई दिन', score: 1 },
        { labelEn: 'More than half the days', labelHi: 'आधे से अधिक दिन', score: 2 },
        { labelEn: 'Nearly every day', labelHi: 'लगभग हर दिन', score: 3 }
      ]
    },
    {
      id: 3,
      category: 'Sleep Architecture & Rest',
      promptEn: 'How often have you struggled with falling asleep, restless mid-night awakening, or waking up completely exhausted?',
      promptHi: 'कितनी बार आपको सोने में कठिनाई, रात में बार-बार नींद टूटने या सुबह थकान महसूस होने की समस्या हुई?',
      options: [
        { labelEn: 'Not at all', labelHi: 'बिलकुल नहीं', score: 0 },
        { labelEn: 'Several days', labelHi: 'कई दिन', score: 1 },
        { labelEn: 'More than half the days', labelHi: 'आधे से अधिक दिन', score: 2 },
        { labelEn: 'Nearly every day', labelHi: 'लगभग हर दिन', score: 3 }
      ]
    },
    {
      id: 4,
      category: 'Somatic Tension & Vitality',
      promptEn: 'How often have you felt physical fatigue, heaviness in the body, or carrying tension in your neck, chest, or shoulders?',
      promptHi: 'कितनी बार आपने शारीरिक भारीपन, अत्यधिक थकान या कंधों-सीने में खिंचाव महसूस किया है?',
      options: [
        { labelEn: 'Not at all', labelHi: 'बिलकुल नहीं', score: 0 },
        { labelEn: 'Several days', labelHi: 'कई दिन', score: 1 },
        { labelEn: 'More than half the days', labelHi: 'आधे से अधिक दिन', score: 2 },
        { labelEn: 'Nearly every day', labelHi: 'लगभग हर दिन', score: 3 }
      ]
    },
    {
      id: 5,
      category: 'Coping & Emotional Overwhelm',
      promptEn: 'How often has emotional stress made it difficult to focus on studies, work, or maintaining relationships with close ones?',
      promptHi: 'कितनी बार तनाव के कारण पढ़ाई, काम या अपनों से बातचीत करने में कठिनाई महसूस हुई?',
      options: [
        { labelEn: 'Not at all', labelHi: 'बिलकुल नहीं', score: 0 },
        { labelEn: 'Several days', labelHi: 'कई दिन', score: 1 },
        { labelEn: 'More than half the days', labelHi: 'आधे से अधिक दिन', score: 2 },
        { labelEn: 'Nearly every day', labelHi: 'लगभग हर दिन', score: 3 }
      ]
    }
  ];

  const currentQ = questions[currentQuestionIndex];
  const selectedAnswer = answers[currentQ.id];

  const handleSelectOption = async (score) => {
    if (isSubmitting) return;

    const updated = { ...answers, [currentQ.id]: score };
    setAnswers(updated);
    setSubmitError('');

    if (currentQuestionIndex < questions.length - 1) {
      setCurrentQuestionIndex((prev) => prev + 1);
      return;
    }

    // Only show a result after the protected backend endpoint succeeds.
    setIsSubmitting(true);
    try {
      const response = await api('/api/screening/submit', 'POST', {
        answers: questions.map((question) => updated[question.id])
      });
      setResult(response);
      setIsCompleted(true);
    } catch (error) {
      const message = error?.message || 'Unable to submit your screening. Please try again.';
      setSubmitError(message);

      // If the session expired or the user is logged out, open the login flow.
      const normalizedMessage = message.toLowerCase();
      if (
        normalizedMessage.includes('not authenticated') ||
        normalizedMessage.includes('unauthorized') ||
        normalizedMessage.includes('token')
      ) {
        onOpenAuth?.('login-patient');
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const handlePrev = () => {
    if (currentQuestionIndex > 0 && !isSubmitting) {
      setSubmitError('');
      setCurrentQuestionIndex((prev) => prev - 1);
    }
  };

  const handleRestart = () => {
    setAnswers({});
    setCurrentQuestionIndex(0);
    setIsCompleted(false);
    setResult(null);
    setSubmitError('');
    setIsSubmitting(false);
  };

  if (isCompleted && result) {
    return (
      <ScreeningResult
        totalScore={result.total_score}
        maxScore={result.max_score ?? questions.length * 3}
        // Pass the server's own triage decision through instead of letting the
        // result screen re-derive it from the raw score (the two threshold
        // implementations had already drifted apart).
        resultState={result.result_state}
        riskLevel={result.risk_level}
        onRestart={handleRestart}
        onNavigateToAssistant={onNavigateToAssistant}
        onNavigateToTherapists={onNavigateToTherapists}
      />
    );
  }

  const progressPercent = ((currentQuestionIndex + 1) / questions.length) * 100;

  return (
    <section className="screening-section" aria-labelledby="screening-title">
      <div className="screening-container">
        <div className="screening-card">
          <div className="screening-progress-bar-wrap">
            <div className="screening-progress-info">
              <span className="step-tag">Question {currentQuestionIndex + 1} of {questions.length}</span>
              <span className="cat-tag">{currentQ.category}</span>
            </div>
            <div className="progress-track-olive">
              <div
                className="progress-fill-olive"
                style={{ width: `${progressPercent}%` }}
                role="progressbar"
                aria-valuenow={progressPercent}
                aria-valuemin={0}
                aria-valuemax={100}
              />
            </div>
          </div>

          <div className="question-prompt-box">
            <h2 id="screening-title" className="question-heading">{currentQ.promptEn}</h2>
            <p className="question-hindi-sub">{currentQ.promptHi}</p>
          </div>

          <div className="screening-options-grid" role="radiogroup" aria-label="Question options">
            {currentQ.options.map((option, index) => {
              const isSelected = selectedAnswer === option.score;
              return (
                <button
                  key={index}
                  type="button"
                  role="radio"
                  aria-checked={isSelected}
                  aria-disabled={isSubmitting}
                  disabled={isSubmitting}
                  className={`screening-opt-btn ${isSelected ? 'selected' : ''}`}
                  onClick={() => handleSelectOption(option.score)}
                >
                  <div className="radio-circle">
                    {isSelected && <span className="radio-inner-dot" />}
                  </div>
                  <div className="opt-text-col">
                    <span className="opt-en">{option.labelEn}</span>
                    <span className="opt-hi">{option.labelHi}</span>
                  </div>
                </button>
              );
            })}
          </div>

          {isSubmitting && (
            <p role="status" aria-live="polite">Submitting your screening...</p>
          )}

          {submitError && (
            <div role="alert" className="screening-submit-error">
              <p>{submitError}</p>
              <p>Please sign in if needed, then select your last answer again to retry.</p>
            </div>
          )}

          <div className="screening-card-footer">
            <button
              type="button"
              className="btn-screen-prev"
              disabled={currentQuestionIndex === 0 || isSubmitting}
              onClick={handlePrev}
            >
              <ArrowLeftIcon size={16} />
              <span>Previous Question</span>
            </button>

            <span className="confidential-seal-text">
              <ShieldCheckIcon size={14} />
              Responses are completely private
            </span>
          </div>

          <div className="screening-clinical-notice">
            <p className="notice-text">
              <strong>Assessment Transparency:</strong> This tool evaluates emotional and somatic stress patterns
              aligned with standard psychometric indicators. It provides decision-support and self-awareness,
              not a medical diagnosis or psychiatric prescription.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
