
import { useState, useEffect, useRef } from 'react';
import Avatar3D from './Avatar3D';
import {
  MicIcon,
  MicOffIcon,
  SendIcon,
  Volume2Icon,
  VolumeXIcon,
  GlobeIcon,
  SparklesIcon,
  HeartPulseIcon,
  ShieldCheckIcon
} from '../Icons';
import { api } from '../../api';

export default function AssistantChat({
  onNavigateToScreening,
  onNavigateToTherapists,
  onOpenAuth
}) {
  const [selectedLanguage, setSelectedLanguage] = useState('hi');
  const [avatarState, setAvatarState] = useState('idle');
  const [inputText, setInputText] = useState('');
  const [isMicActive, setIsMicActive] = useState(false);
  const [ttsEnabled, setTtsEnabled] = useState(true);
  const [speechVolume, setSpeechVolume] = useState(0.8);

  const recognitionRef = useRef(null);
  const synthRef = useRef(window.speechSynthesis || null);

  // Ref for chat messages container only
  const messagesContainerRef = useRef(null);

  const msgIdCounter = useRef(10);

  // /api/chat only supports hi and en; the other greetings are UI-only.
  const BACKEND_LANGUAGES = ['hi', 'en'];

  const languages = [
    { code: 'hi', label: 'हिन्दी (Hindi)', voiceLang: 'hi-IN' },
    { code: 'en', label: 'English', voiceLang: 'en-IN' },
    { code: 'bn', label: 'বাংলা (Bengali)', voiceLang: 'bn-IN' },
    { code: 'mr', label: 'मराठी (Marathi)', voiceLang: 'mr-IN' },
    { code: 'ta', label: 'தமிழ் (Tamil)', voiceLang: 'ta-IN' }
  ];

  const getGreeting = (lang) => {
    switch (lang) {
      case 'en':
        return 'Hello, I am Nurse Ananya. Whatever stress or weight you are carrying in your mind today, you can share it here safely. How are you feeling right now?';

      case 'bn':
        return 'নমস্কার। আমি নার্স অনন্যা। আপনার মনের যে কোনো উদ্বেগ আপনি নিঃসংকোচে বলতে পারেন। আপনি আজ কেমন অনুভব করছেন?';

      case 'mr':
        return 'नमस्कार. मी नर्स अनन्या आहे. तुमच्या मनातील कोणताही ताण किंवा भावना तुम्ही मनमोकळेपणाने सांगू शकता. तुम्हाला आज कसे वाटत आहे?';

      case 'ta':
        return 'வணக்கம், நான் செவிலியர் அனன்யா. உங்கள் மனதில் இருக்கும் கவலைகளை தயக்கமின்றி பகிர்ந்துகொள்ளலாம். இன்று நீங்கள் எப்படி உணர்கிறீர்கள்?';

      default:
        return 'नमस्ते। मैं नर्स अनन्या हूँ। आपके मन में जो भी उलझन या तनाव है, आप मुझसे बेझिझक साझा कर सकते हैं। आप आज कैसा महसूस कर रहे हैं?';
    }
  };

  const [messages, setMessages] = useState([
    {
      id: 1,
      sender: 'assistant',
      text: getGreeting('hi'),
      timestamp: 'Just now'
    }
  ]);

  // Stores the latest completed screening result returned by the backend.
  const [screeningResult, setScreeningResult] = useState(null);

  const handleLanguageChange = (newLang) => {
    setSelectedLanguage(newLang);

    if (messages.length <= 1) {
      setMessages([
        {
          id: 1,
          sender: 'assistant',
          text: getGreeting(newLang),
          timestamp: 'Just now'
        }
      ]);
    }
  };

  // Scroll ONLY inside the messages container
  useEffect(() => {
    const container = messagesContainerRef.current;

    if (!container) return;

    requestAnimationFrame(() => {
      container.scrollTop = container.scrollHeight;
    });
  }, [messages, avatarState]);

  // Text-to-speech
  const speakResponse = (text) => {
    if (!ttsEnabled || !synthRef.current) return;

    synthRef.current.cancel();

    const utterance = new SpeechSynthesisUtterance(text);

    const langObj = languages.find(
      l => l.code === selectedLanguage
    );

    utterance.lang = langObj ? langObj.voiceLang : 'en-US';
    utterance.rate = 0.95;
    utterance.pitch = 1.05;

    utterance.onstart = () => {
      setAvatarState('speaking');
      setSpeechVolume(1);
    };

    utterance.onend = () => {
      setAvatarState('idle');
      setSpeechVolume(0);
    };

    utterance.onerror = () => {
      setAvatarState('idle');
      setSpeechVolume(0);
    };

    synthRef.current.speak(utterance);
  };

  // Stop speech when component unmounts
  useEffect(() => {
    const synth = synthRef.current;

    return () => {
      if (synth) {
        synth.cancel();
      }
    };
  }, []);

  // Microphone speech recognition
  const toggleMicrophone = () => {
    if (isMicActive) {
      if (recognitionRef.current) {
        recognitionRef.current.stop();
      }

      setIsMicActive(false);
      setAvatarState('idle');
      return;
    }

    const SpeechRecognition =
      window.SpeechRecognition ||
      window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
      setIsMicActive(true);
      setAvatarState('listening');

      setTimeout(() => {
        const simulatedText =
          selectedLanguage === 'hi'
            ? 'मुझे आजकल पढ़ाई और भविष्य को लेकर बहुत चिंता हो रही है, नींद भी ठीक से नहीं आती।'
            : 'I have been feeling constantly anxious about exams and unable to sleep well.';

        setInputText(simulatedText);
        setIsMicActive(false);
        setAvatarState('idle');
      }, 3000);

      return;
    }

    try {
      const recognition = new SpeechRecognition();

      recognitionRef.current = recognition;

      const langObj = languages.find(
        l => l.code === selectedLanguage
      );

      recognition.lang = langObj
        ? langObj.voiceLang
        : 'hi-IN';

      recognition.interimResults = false;
      recognition.maxAlternatives = 1;

      recognition.onstart = () => {
        setIsMicActive(true);
        setAvatarState('listening');
      };

      recognition.onresult = (event) => {
        const transcript =
          event.results[0][0].transcript;

        setInputText(transcript);
        handleSendMessage(transcript);
      };

      recognition.onerror = () => {
        setIsMicActive(false);
        setAvatarState('idle');
      };

      recognition.onend = () => {
        setIsMicActive(false);
        setAvatarState('idle');
      };

      recognition.start();

    } catch {
      setIsMicActive(false);
      setAvatarState('idle');
    }
  };

  // Send message to backend
  const handleSendMessage = (textToSend = null) => {
    const text = (
      typeof textToSend === 'string'
        ? textToSend
        : inputText
    ).trim();

    if (!text) return;

    msgIdCounter.current += 1;

    const userMsg = {
      id: msgIdCounter.current,
      sender: 'user',
      text: text,
      timestamp: new Date().toLocaleTimeString([], {
        hour: '2-digit',
        minute: '2-digit'
      })
    };

    setMessages(prev => [...prev, userMsg]);
    setInputText('');
    setAvatarState('thinking');

    api('/api/chat', 'POST', {
  message: text,
  language: BACKEND_LANGUAGES.includes(selectedLanguage) ? selectedLanguage : 'en',
  history: messages.map((m) => ({
    role: m.sender === 'assistant' ? 'assistant' : 'user',
    text: m.text
  }))
})
      .then((data) => {
        if (
          data.screening_status === 'completed' &&
          data.screening_result
        ) {
          setScreeningResult(data.screening_result);
        }

        msgIdCounter.current += 1;

        setMessages(prev => [
          ...prev,
          {
            id: msgIdCounter.current,
            sender: 'assistant',
            text: data.reply,
            timestamp: new Date().toLocaleTimeString([], {
              hour: '2-digit',
              minute: '2-digit'
            })
          }
        ]);

        setAvatarState('idle');
        speakResponse(data.reply);
      })
      .catch((error) => {
        setAvatarState('idle');

        // /api/chat now requires a signed-in user, so a missing or expired
        // token should open the login dialog instead of blaming the server.
        const message = error?.message || 'Backend se connect nahi ho paya.';

        if (/token|unauthorized|sign in/i.test(message)) {
          onOpenAuth?.('login-patient');
        }

        msgIdCounter.current += 1;

        setMessages(prev => [
          ...prev,
          {
            id: msgIdCounter.current,
            sender: 'assistant',
            text: message,
            timestamp: 'Just now'
          }
        ]);
      });
  };

  const quickPrompts = selectedLanguage === 'hi'
    ? [
        'परीक्षा के तनाव से बहुत घबराहट हो रही है',
        'रात को ठीक से नींद नहीं आती',
        'किसी काम में मन नहीं लगता, बहुत अकेलापन है'
      ]
    : [
        'I feel overwhelmed by deadlines and exams',
        'Having trouble sleeping and constantly overthinking',
        'Feeling emotionally exhausted and disconnected'
      ];

  return (
    <section
      className="assistant-section"
      aria-label="AI Wellness Assistant"
    >
      <div className="assistant-container">

        {/* Top Control Bar */}
        <div className="assistant-top-bar">

          <div className="assistant-badge-group">
            <span className="live-status-dot" />
            <span className="assistant-title-text">
              नर्स अनन्या • Interactive 3D Wellness Companion
            </span>
          </div>

          <div className="assistant-controls-right">

            {/* Language Selector */}
            <div className="lang-picker-wrapper">
              <GlobeIcon size={16} className="lang-icon" />

              <select
                value={selectedLanguage}
                onChange={(e) =>
                  handleLanguageChange(e.target.value)
                }
                className="lang-select"
                aria-label="Select conversation language"
              >
                {languages.map(l => (
                  <option key={l.code} value={l.code}>
                    {l.label}
                  </option>
                ))}
              </select>
            </div>

            {/* Voice Toggle */}
            <button
              type="button"
              className={`btn-tts-toggle ${ttsEnabled ? 'active' : ''}`}
              onClick={() => {
                if (ttsEnabled && synthRef.current) {
                  synthRef.current.cancel();
                  setAvatarState('idle');
                }

                setTtsEnabled(!ttsEnabled);
              }}
              title={
                ttsEnabled
                  ? 'Mute spoken voice'
                  : 'Enable spoken voice'
              }
            >
              {ttsEnabled
                ? <Volume2Icon size={16} />
                : <VolumeXIcon size={16} />}

              <span>
                {ttsEnabled ? 'Voice On' : 'Voice Off'}
              </span>
            </button>

          </div>
        </div>

        {/* Main Interface */}
        <div className="assistant-main-grid">

          {/* Left Column: Avatar */}
          <div className="avatar-viewport-panel">

            <Avatar3D
              avatarState={avatarState}
              speechVolume={speechVolume}
            />

            {/* Quick Pathways */}
            <div className="avatar-care-bridge-card">

              <div className="bridge-header">
                <SparklesIcon
                  size={16}
                  className="bridge-icon"
                />

                <span className="bridge-title">
                  Ready for structured guidance?
                </span>
              </div>

              <p className="bridge-desc">
                Transition smoothly to a self-guided psychometric assessment to evaluate your wellness score.
              </p>

              <div className="bridge-buttons-col">

                <button
                  type="button"
                  className="btn-bridge-screening"
                  onClick={onNavigateToScreening}
                >
                  <SparklesIcon size={14} />
                  <span>
                    Take 2-Min Mental Health Screening
                  </span>
                </button>

                <button
                  type="button"
                  className="btn-bridge-therapist"
                  onClick={onNavigateToTherapists}
                >
                  <HeartPulseIcon size={14} />
                  <span>
                    Browse Campus & Licensed Therapists
                  </span>
                </button>

              </div>
            </div>
          </div>

          {/* Right Column: Chat */}
          <div className="chat-conversation-panel">

            {/* Messages Feed */}
            <div
              className="messages-scroll-area"
              ref={messagesContainerRef}
            >
              {messages.map((m) => (
                <div
                  key={m.id}
                  className={`message-row ${
                    m.sender === 'user'
                      ? 'row-user'
                      : 'row-assistant'
                  }`}
                >
                  {m.sender === 'assistant' && (
                    <div className="assistant-avatar-tiny">
                      <span>HA</span>
                    </div>
                  )}

                  <div
                    className={`message-bubble ${
                      m.sender === 'user'
                        ? 'bubble-user'
                        : 'bubble-assistant'
                    }`}
                  >
                    <p className="bubble-text">
                      {m.text}
                    </p>

                    <span className="bubble-time">
                      {m.timestamp}
                    </span>
                  </div>
                </div>
              ))}

              {/* Completed screening result and support recommendation */}
              {screeningResult && (
                <div
                  className="hridya-screening-result-card"
                  role="status"
                  aria-live="polite"
                  style={{
                    margin: '16px 8px',
                    padding: '18px',
                    border: '1px solid rgba(99, 102, 241, 0.28)',
                    borderRadius: '16px',
                    background: 'rgba(99, 102, 241, 0.08)',
                    color: 'inherit'
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '9px',
                      marginBottom: '10px'
                    }}
                  >
                    <ShieldCheckIcon size={18} />
                    <strong>
                      Your wellness screening is complete
                    </strong>
                  </div>

                  {screeningResult.recommendation?.therapist_recommended ? (
                    <>
                      <p style={{ margin: '0 0 10px', lineHeight: 1.55 }}>
                        Consider speaking with a mental-health professional.
                        A conversation with a qualified professional may help
                        you explore what you are experiencing and the support
                        available to you.
                      </p>
                    </>
                  ) : (
                    <p style={{ margin: '0 0 10px', lineHeight: 1.55 }}>
                      Keep looking after your well-being. This screening result
                      does not rule out mental-health concerns, and you can
                      still speak with a professional whenever you feel it
                      would be helpful.
                    </p>
                  )}

                  {screeningResult.recommendation?.message && (
                    <p style={{ margin: '0 0 10px', lineHeight: 1.55 }}>
                      {screeningResult.recommendation.message}
                    </p>
                  )}

                  <p
                    style={{
                      margin: '0 0 14px',
                      fontSize: '0.82rem',
                      lineHeight: 1.5,
                      opacity: 0.82
                    }}
                  >
                    This is a research screening estimate, not a clinical
                    diagnosis. It cannot determine your mental-health status
                    on its own.
                  </p>

                  <button
                    type="button"
                    className="btn-bridge-therapist"
                    onClick={onNavigateToTherapists}
                    style={{ width: '100%', justifyContent: 'center' }}
                  >
                    <HeartPulseIcon size={14} />
                    <span>Explore therapist support</span>
                  </button>
                </div>
              )}

              {/* Typing Indicator */}
              {avatarState === 'thinking' && (
                <div className="message-row row-assistant">

                  <div className="assistant-avatar-tiny">
                    <span>HA</span>
                  </div>

                  <div className="message-bubble bubble-assistant bubble-typing">
                    <span className="typing-dot" />
                    <span className="typing-dot" />
                    <span className="typing-dot" />
                  </div>

                </div>
              )}
            </div>

            {/* Quick Suggestions */}
            <div className="quick-prompts-bar">
              <span className="prompts-label">
                Quick check-in:
              </span>

              <div className="prompts-slider">
                {quickPrompts.map((p, i) => (
                  <button
                    key={i}
                    type="button"
                    className="prompt-chip"
                    onClick={() => handleSendMessage(p)}
                  >
                    {p}
                  </button>
                ))}
              </div>
            </div>

            {/* Input & Voice Controls */}
            <div className="chat-input-container">

              <button
                type="button"
                className={`btn-mic-large ${
                  isMicActive ? 'mic-listening-active' : ''
                }`}
                onClick={toggleMicrophone}
                aria-label={
                  isMicActive
                    ? 'Stop listening'
                    : 'Start speaking with microphone'
                }
                title={
                  isMicActive
                    ? 'Listening... click to stop'
                    : 'Click to speak via microphone'
                }
              >
                {isMicActive
                  ? <MicOffIcon size={20} />
                  : <MicIcon size={20} />}

                {isMicActive && (
                  <span className="mic-wave-ring" />
                )}
              </button>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  handleSendMessage();
                }}
                className="input-form-inner"
              >
                <input
                  type="text"
                  placeholder={
                    isMicActive
                      ? 'Listening... speak now'
                      : selectedLanguage === 'hi'
                        ? 'यहाँ अपने विचार या भावनाएं लिखें...'
                        : 'Type your thoughts or feelings here...'
                  }
                  value={inputText}
                  onChange={(e) => setInputText(e.target.value)}
                  className="chat-text-input"
                />

                <button
                  type="submit"
                  disabled={!inputText.trim()}
                  className="btn-chat-send"
                  aria-label="Send message"
                >
                  <SendIcon size={18} />
                </button>

              </form>
            </div>

            {/* Confidentiality Footer */}
            <div className="chat-confidential-foot">
              <ShieldCheckIcon
                size={13}
                className="foot-shield"
              />

              <span>
                All conversations with Nurse Ananya are strictly private and encrypted.
              </span>
            </div>

          </div>
        </div>
      </div>
    </section>
  );
}
