import { useEffect, useLayoutEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import markup from './landing.html?raw';
import styles from './landing.css?inline';
import { createParticleField } from './particleField';
import { initLanding } from './initLanding';
import { loadGsap } from './loadGsap';
import { settleMotionMode } from './motionMode';
import { useBootLoader } from '../context/useBootLoader';
import FreddyChatbot from '../components/freddy/FreddyChatbot';

/**
 * Public homepage. The markup, styles and WebGL engine are plain HTML, CSS and JavaScript, so React
 * only owns their lifetime: it places the page in `hostRef`, starts the engine, and on the way out
 * stops every loop, listener, timer, GSAP animation and WebGL resource.
 */
export default function Landing() {
  const hostRef = useRef(null);
  const navigate = useNavigate();
  const navigateRef = useRef(navigate);
  const loader = useBootLoader();
  const loaderRef = useRef(loader);

  useLayoutEffect(() => {
    loaderRef.current = loader;
  }, [loader]);

  useEffect(() => {
    navigateRef.current = navigate;
  }, [navigate]);

  useLayoutEffect(() => {
    const host = hostRef.current;
    const previousTitle = document.title;
    document.title = 'EvidenceAI — Evidence-Aware Adaptive RAG for Document Intelligence';

    const style = document.createElement('style');
    style.dataset.owner = 'landing';
    style.textContent = styles;
    document.head.append(style);

    const clearMotionMode = settleMotionMode();
    host.innerHTML = markup;

    let cancelled = false;
    let particles = null;
    let disposeLanding = null;
    let raf1 = 0;
    let raf2 = 0;
    const activeLoader = loaderRef.current;
    const managedVeil = Boolean(activeLoader?.isActive);

    if (managedVeil) {
      host.classList.add('landing--pending');
      activeLoader.registerExitCallback?.(() => {
        host.classList.remove('landing--pending');
        host.classList.add('landing--revealing');
        particles?.reveal?.();
        host.dispatchEvent(new CustomEvent('landing:reveal'));
      });
    } else {
      host.classList.remove('landing--pending', 'landing--revealing');
    }

    loadGsap()
      .then(() => {
        if (cancelled) return;
        activeLoader?.markMilestone?.('engineReady', true);
        try {
          particles = createParticleField();
          window.EvidenceParticles = particles;
        } catch (err) {
          console.warn('[EvidenceAI Landing] Particle canvas initialization skipped:', err);
        }
        activeLoader?.markMilestone?.('particlesOrAuthReady', true);
        try {
          disposeLanding = initLanding({ root: host, particles, managedVeil });
        } catch (err) {
          console.warn('[EvidenceAI Landing] Scene initialization fallback:', err);
        }
        const anchor = window.location.hash.slice(1);
        if (anchor) document.getElementById(anchor)?.scrollIntoView();
        if (managedVeil) {
          raf1 = requestAnimationFrame(() => {
            raf2 = requestAnimationFrame(() => {
              if (!cancelled) {
                activeLoader?.markMilestone?.('interactiveReady', true);
              }
            });
          });
        } else {
          particles?.reveal?.();
        }
      })
      .catch((err) => {
        if (cancelled) return;
        console.warn('[EvidenceAI Landing] Engine preload failed, unlocking page:', err);
        activeLoader?.markMilestone?.('engineReady', true);
        activeLoader?.markMilestone?.('particlesOrAuthReady', true);
        activeLoader?.markMilestone?.('interactiveReady', true);
      });

    // Links to application routes go through React Router; in-page anchors stay native
    const onClick = (e) => {
      const link = e.target.closest('a[href^="/"]');
      if (!link || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      navigateRef.current(link.getAttribute('href'));
    };
    host.addEventListener('click', onClick);

    return () => {
      cancelled = true;
      cancelAnimationFrame(raf1);
      cancelAnimationFrame(raf2);
      activeLoader?.registerExitCallback?.(null);
      host.removeEventListener('click', onClick);
      host.classList.remove('landing--pending', 'landing--revealing');
      disposeLanding?.();
      particles?.dispose();
      delete window.EvidenceParticles;
      host.replaceChildren();
      clearMotionMode();
      style.remove();
      document.title = previousTitle;
    };
  }, []);

  return (
    <>
      <div ref={hostRef} className="landing" />
      <FreddyChatbot />
    </>
  );
}
