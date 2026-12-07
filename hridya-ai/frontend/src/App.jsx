
import { useState, useEffect } from 'react';
import Navbar from './components/Navbar';
import LandingPage from './components/LandingPage';
import AssistantChat from './components/Avatar/AssistantChat';
import ScreeningFlow from './components/Screening/ScreeningFlow';
import TherapistDirectory from './components/Therapists/TherapistDirectory';
import AuthModal from './components/Auth/AuthModal';
import Footer from './components/Footer';
import { api, clearToken, getToken } from './api';
import './App.css';

const VALID_VIEWS = ['home', 'assistant', 'screening', 'therapists'];

export default function App() {
  const [activeView, setActiveView] = useState(() => {
    const savedView = sessionStorage.getItem('activeView');
    return VALID_VIEWS.includes(savedView) ? savedView : 'home';
  });

  const [isAuthOpen, setIsAuthOpen] = useState(false);
  const [authInitialView, setAuthInitialView] = useState('choice');
  const [currentUser, setCurrentUser] = useState(null);

  // Restore login session after refresh
  useEffect(() => {
    const restoreSession = async () => {
      if (!getToken()) return;

      try {
        const user = await api('/auth/me');
        setCurrentUser(user);
      } catch (error) {
        clearToken();
        setCurrentUser(null);
      }
    };

    restoreSession();
  }, []);

  const handleOpenAuth = (view = 'choice') => {
    setAuthInitialView(view);
    setIsAuthOpen(true);
  };

  const handleCloseAuth = () => {
    setIsAuthOpen(false);
  };

  const handleLoginSuccess = (user) => {
    setCurrentUser(user);
    setIsAuthOpen(false);
  };

  const handleLogout = () => {
    clearToken();
    setCurrentUser(null);
    navigateToView('home');
  };

  const navigateToView = (viewName) => {
    if (!VALID_VIEWS.includes(viewName)) return;

    setActiveView(viewName);
    sessionStorage.setItem('activeView', viewName);

    window.scrollTo({
      top: 0,
      behavior: 'smooth'
    });
  };

  return (
    <div className="hridaya-root-app">
      <a href="#primary-view-container" className="skip-link">
        Skip to main content
      </a>

      <Navbar
        activeView={activeView}
        setActiveView={navigateToView}
        onOpenAuth={handleOpenAuth}
        currentUser={currentUser}
        onLogout={handleLogout}
      />

      <main id="primary-view-container" className="view-content-wrapper">
        {activeView === 'home' && (
          <LandingPage
            onGetStarted={() => navigateToView('assistant')}
            onOpenScreening={() => navigateToView('screening')}
            onOpenTherapists={() => navigateToView('therapists')}
            onOpenAuth={handleOpenAuth}
          />
        )}

        {activeView === 'assistant' && (
          <AssistantChat
            onNavigateToScreening={() => navigateToView('screening')}
            onNavigateToTherapists={() => navigateToView('therapists')}
            onOpenAuth={handleOpenAuth}
          />
        )}

        {activeView === 'screening' && (
          <ScreeningFlow
            onNavigateToAssistant={() => navigateToView('assistant')}
            onNavigateToTherapists={() => navigateToView('therapists')}
            onOpenAuth={handleOpenAuth}
          />
        )}

        {activeView === 'therapists' && (
          <TherapistDirectory
            onOpenAuth={handleOpenAuth}
            currentUser={currentUser}
          />
        )}
      </main>

      <Footer onNavigate={navigateToView} />

      <AuthModal
        isOpen={isAuthOpen}
        onClose={handleCloseAuth}
        initialView={authInitialView}
        onLoginSuccess={handleLoginSuccess}
      />
    </div>
  );
}
