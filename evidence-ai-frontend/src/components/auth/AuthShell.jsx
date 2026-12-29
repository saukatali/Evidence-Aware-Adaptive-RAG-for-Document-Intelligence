import { Suspense, cloneElement, useEffect } from 'react';
import { Link, useLocation, useOutlet } from 'react-router-dom';
import { AnimatePresence, motion } from 'motion/react';
import { ArrowLeft } from 'lucide-react';
import { useBootLoader } from '../../context/useBootLoader';
import { useSceneCapability } from '../../utils/useSceneCapability';
import AuthParticles from './AuthParticles';
import EvidenceAILogo from '../common/EvidenceAILogo';
import '../../styles/auth.css';

const EASE_OUT = [0.22, 1, 0.36, 1];

const AUTH_ROUTES = {
  '/login': {
    documentTitle: 'Sign in — EvidenceAI',
    title: 'Sign in',
    subtitle: 'Continue to your documents, research sessions, and verified evidence.',
    headlineLine1: 'It doesn’t just answer.',
    headlineEmphasis: 'It proves.',
    support: 'Every answer traces back to a document, a page and a passage.',
    footerPrefix: 'New to EvidenceAI?',
    footerLink: 'Create an account',
    footerTo: '/register',
  },
  '/register': {
    documentTitle: 'Create an account — EvidenceAI',
    title: 'Create your account',
    subtitle: 'Keep your documents, searches, and verified evidence in a private workspace.',
    headlineLine1: 'Ask. Trace.',
    headlineEmphasis: 'Verify.',
    support: 'Add your documents, ask across all of them, and check every claim against its source.',
    footerPrefix: 'Already have an account?',
    footerLink: 'Sign in',
    footerTo: '/login',
  },
  '/verify-email': {
    documentTitle: 'Verify Your Email — EvidenceAI',
    title: 'Verify Your Email',
    subtitle: "We've sent a 6-digit verification code to your email address.",
    headlineLine1: 'Trust starts with',
    headlineEmphasis: 'proof.',
    support: 'One quick step to protect your private research workspace and verify your identity.',
    footerPrefix: 'Need to use a different email?',
    footerLink: 'Back to registration',
    footerTo: '/register',
  },
  '/forgot-password': {
    documentTitle: 'Forgot Your Password? — EvidenceAI',
    title: 'Forgot Your Password?',
    subtitle: 'Enter your registered email address to receive a password reset verification code.',
    headlineLine1: 'Secure recovery,',
    headlineEmphasis: 'verified.',
    support: 'We’ll send a short-lived 6-digit code so only you can reset access to your workspace.',
    footerPrefix: 'Remembered your password?',
    footerLink: 'Back to Sign In',
    footerTo: '/login',
  },
  '/forgot-password/verify': {
    documentTitle: 'Verify Reset Code — EvidenceAI',
    title: 'Verify Reset Code',
    subtitle: 'Enter the 6-digit code sent to your email address to continue.',
    headlineLine1: 'Check your',
    headlineEmphasis: 'inbox.',
    support: 'Your verification code expires in 5 minutes and can only be used once.',
    footerPrefix: 'Wrong email address?',
    footerLink: 'Back to Forgot Password',
    footerTo: '/forgot-password',
  },
  '/forgot-password/reset': {
    documentTitle: 'Reset Password — EvidenceAI',
    title: 'Create New Password',
    subtitle: 'Choose a strong password to protect your Evidence AI account.',
    headlineLine1: 'Fresh start,',
    headlineEmphasis: 'locked tight.',
    support: 'Once updated, previous sessions will be signed out automatically.',
    footerPrefix: 'Changed your mind?',
    footerLink: 'Back to Sign In',
    footerTo: '/login',
  },
};

/**
 * Persistent pure-black frame shared across Sign In and Sign Up.
 * Keeps the header logo and single AuthParticles canvas mounted continuously
 * while smoothly crossfading editorial copy and form content between routes.
 */
export default function AuthShell() {
  const { pathname } = useLocation();
  const outlet = useOutlet();
  const loader = useBootLoader();
  const { reducedMotion } = useSceneCapability();

  const routeKey = AUTH_ROUTES[pathname] ? pathname : '/login';
  const meta = AUTH_ROUTES[routeKey];
  const entranceReady = !loader || !loader.isActive || loader.phase === 'exiting';

  useEffect(() => {
    const previous = document.title;
    document.title = meta.documentTitle;
    document.documentElement.classList.add('auth-open');
    return () => {
      document.title = previous;
      document.documentElement.classList.remove('auth-open');
    };
  }, [meta.documentTitle]);

  // Pre-warm sibling route chunk so Sign In <-> Sign Up switching stays instantaneous
  useEffect(() => {
    if (routeKey === '/login') {
      import('../../pages/Register').catch(() => {});
    } else {
      import('../../pages/Login').catch(() => {});
    }
  }, [routeKey]);

  return (
    <div className={`auth ${entranceReady ? 'auth--ready' : 'auth--waiting'}`} data-theme="dark">
      <AuthParticles />

      <header className="auth-bar">
        <Link to="/" className="auth-brand" aria-label="EvidenceAI home">
          <EvidenceAILogo
            variant="navbar"
            size="md"
            animated={entranceReady}
            className="ev-logo-root--auth"
          />
        </Link>
        <Link to="/" className="auth-back">
          <ArrowLeft size={14} aria-hidden="true" />
          <span>Back to homepage</span>
        </Link>
      </header>

      <main className="auth-main">
        <div className="auth-statement">
          <AnimatePresence mode="wait" initial={true}>
            {entranceReady && (
              <motion.div
                key={routeKey}
                className="auth-statement-inner"
                initial={reducedMotion ? false : { opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={
                  reducedMotion
                    ? { opacity: 0 }
                    : { opacity: 0, y: -6, transition: { duration: 0.16, ease: EASE_OUT } }
                }
              >
                <p className="auth-headline">
                  <motion.span
                    className="auth-headline-line"
                    initial={reducedMotion ? false : { opacity: 0, y: 12 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.45, ease: EASE_OUT }}
                  >
                    {meta.headlineLine1}
                  </motion.span>
                  <motion.em
                    className="auth-headline-emphasis"
                    initial={reducedMotion ? false : { opacity: 0, y: 14 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.46, delay: 0.08, ease: EASE_OUT }}
                  >
                    {meta.headlineEmphasis}
                  </motion.em>
                </p>
                <motion.p
                  className="auth-support"
                  initial={reducedMotion ? false : { opacity: 0, y: 10 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.42, delay: 0.16, ease: EASE_OUT }}
                >
                  {meta.support}
                </motion.p>
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        <section className="auth-panel" aria-labelledby="auth-title">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={routeKey}
              className="auth-panel-inner"
              initial={reducedMotion ? false : { opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={
                reducedMotion
                  ? { opacity: 0 }
                  : { opacity: 0, y: -8, transition: { duration: 0.18, ease: EASE_OUT } }
              }
              transition={{ duration: 0.24, ease: EASE_OUT }}
            >
              <h1 id="auth-title" className="auth-title">
                {meta.title}
              </h1>
              <p className="auth-subtitle">{meta.subtitle}</p>
              <Suspense fallback={null}>
                {outlet ? cloneElement(outlet, { key: routeKey }) : null}
              </Suspense>
              <p className="auth-footer">
                {meta.footerPrefix} <Link to={meta.footerTo}>{meta.footerLink}</Link>
              </p>
            </motion.div>
          </AnimatePresence>
        </section>
      </main>
    </div>
  );
}
