import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import EvidenceAILoader from '../components/common/EvidenceAILoader';
import {
  BOOT_FAILSAFE_MS,
  computeMilestonePercent,
  EXIT_FADE_MS,
  FONT_PRELOAD_SPECS,
  REVEAL_DURATION_MS,
} from '../components/common/loadingStages';
import { LoadingContext } from './loadingContextInstance';

function hasIntroForceParam(search) {
  if (!search) return false;
  try {
    return new URLSearchParams(search).get('intro') === '1';
  } catch {
    return false;
  }
}

/**
 * Coordinates one persistent initial-boot EvidenceAILoader overlay across suspense chunks,
 * landing page engine initialization, and session verification.
 * - Full page load / refresh ALWAYS plays the complete 360° dynamic sparrow intro.
 * - Navigating with `?intro=1` replays the full intro on demand during development.
 * - Normal internal navigation between app routes does NOT restart the splash screen.
 * - A graceful failsafe timeout prevents hanging if an external font or WebGL context stalls.
 */
export function LoadingProvider({ children }) {
  const location = useLocation();
  const bootTimeRef = useRef(0);
  const exitCallbackRef = useRef(null);
  const handledIntroSearchRef = useRef(
    hasIntroForceParam(location.search) ? `${location.pathname}${location.search}` : ''
  );

  const [replayKey, setReplayKey] = useState(0);
  const [phase, setPhase] = useState('active'); // 'active' | 'completing' | 'exiting' | 'done'
  const [milestones, setMilestones] = useState(() => ({
    domMounted: typeof document !== 'undefined' && document.readyState === 'complete',
    fontsReady: false,
    engineReady: false,
    particlesOrAuthReady: false,
    interactiveReady: false,
  }));

  const markMilestone = useCallback((key, value = true) => {
    setMilestones((prev) => {
      if (prev[key] === value) return prev;
      return { ...prev, [key]: value };
    });
  }, []);

  const registerExitCallback = useCallback((fn) => {
    exitCallbackRef.current = typeof fn === 'function' ? fn : null;
  }, []);

  // Support development force-replay via `?intro=1` on any navigation (without breaking internal routes)
  useEffect(() => {
    const routeKey = `${location.pathname}${location.search}`;
    if (!hasIntroForceParam(location.search)) {
      handledIntroSearchRef.current = '';
      return;
    }
    if (handledIntroSearchRef.current === routeKey) return;
    handledIntroSearchRef.current = routeKey;
    bootTimeRef.current = typeof performance !== 'undefined' ? performance.now() : Date.now();
    setPhase('active');
    setReplayKey((k) => k + 1);
    setMilestones((prev) => ({
      domMounted: true,
      fontsReady: true,
      engineReady: prev.engineReady || location.pathname !== '/',
      particlesOrAuthReady: prev.particlesOrAuthReady || location.pathname !== '/',
      interactiveReady: prev.interactiveReady || location.pathname !== '/',
    }));
  }, [location.pathname, location.search]);

  // Track real browser font and window load completion once on mount
  useEffect(() => {
    let mounted = true;
    bootTimeRef.current = typeof performance !== 'undefined' ? performance.now() : Date.now();

    const markDomLoaded = () => {
      if (mounted) markMilestone('domMounted', true);
    };

    if (document.readyState === 'complete') {
      markDomLoaded();
    } else {
      window.addEventListener('load', markDomLoaded, { once: true });
    }

    const fontFaces = document.fonts;
    const fontLoadTasks = fontFaces?.load
      ? FONT_PRELOAD_SPECS.map((spec) => fontFaces.load(spec).catch(() => []))
      : [];
    Promise.all([...fontLoadTasks, fontFaces?.ready ?? Promise.resolve()])
      .catch(() => [])
      .then(() => {
        if (mounted) markMilestone('fontsReady', true);
      });

    // Graceful failsafe so external/WebGL errors can never leave the splash stuck below 100%
    const failsafeTimer = window.setTimeout(() => {
      if (!mounted) return;
      setMilestones((prev) => {
        const allReady =
          prev.domMounted &&
          prev.fontsReady &&
          prev.engineReady &&
          prev.particlesOrAuthReady &&
          prev.interactiveReady;
        if (!allReady) {
          console.warn('[EvidenceAI Loader] Failsafe unlocked startup splash after waiting for resources.');
        }
        return {
          domMounted: true,
          fontsReady: true,
          engineReady: true,
          particlesOrAuthReady: true,
          interactiveReady: true,
        };
      });
    }, BOOT_FAILSAFE_MS);

    return () => {
      mounted = false;
      window.removeEventListener('load', markDomLoaded);
      window.clearTimeout(failsafeTimer);
    };
  }, [markMilestone]);

  const genuineReady = Boolean(
    milestones.domMounted &&
      milestones.fontsReady &&
      milestones.engineReady &&
      milestones.particlesOrAuthReady &&
      milestones.interactiveReady
  );

  // Advance to 100% only once genuinely ready AND the 360° orbit choreography completes
  useEffect(() => {
    if (phase !== 'active' || !genuineReady) return undefined;

    const now = typeof performance !== 'undefined' ? performance.now() : Date.now();
    const elapsed = now - bootTimeRef.current;
    const remainingReveal = Math.max(0, REVEAL_DURATION_MS - 180 - elapsed);

    const completeTimer = window.setTimeout(() => {
      setPhase('completing');
    }, remainingReveal);

    return () => {
      window.clearTimeout(completeTimer);
    };
  }, [phase, genuineReady, replayKey]);

  // Brief 100% golden-ring hold after sparrow lands before fading smoothly into the dashboard
  useEffect(() => {
    if (phase !== 'completing') return undefined;
    const exitTimer = window.setTimeout(() => {
      setPhase('exiting');
      exitCallbackRef.current?.();
    }, 360);
    return () => window.clearTimeout(exitTimer);
  }, [phase]);

  // Unmount overlay cleanly after CSS fade-out completes
  useEffect(() => {
    if (phase !== 'exiting') return undefined;
    const doneTimer = window.setTimeout(() => {
      setPhase('done');
    }, EXIT_FADE_MS);
    return () => window.clearTimeout(doneTimer);
  }, [phase]);

  const showCompleteState = phase === 'completing' || phase === 'exiting' || phase === 'done';
  const progress = computeMilestonePercent(milestones, showCompleteState);

  const api = useMemo(
    () => ({
      phase,
      isActive: phase !== 'done',
      markMilestone,
      registerExitCallback,
    }),
    [phase, markMilestone, registerExitCallback]
  );

  return (
    <LoadingContext.Provider value={api}>
      {children}
      {phase !== 'done' && (
        <EvidenceAILoader
          id="intro-veil"
          progress={progress}
          isReady={showCompleteState}
          exiting={phase === 'exiting'}
          replayKey={replayKey}
        />
      )}
    </LoadingContext.Provider>
  );
}
