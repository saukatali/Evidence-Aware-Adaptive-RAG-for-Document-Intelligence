import { useState, useEffect } from 'react';

let cachedWebGLSupport = null;

function checkWebGLSupport() {
  if (cachedWebGLSupport !== null) return cachedWebGLSupport;
  if (typeof window === 'undefined' || typeof document === 'undefined') {
    cachedWebGLSupport = false;
    return false;
  }
  try {
    const canvas = document.createElement('canvas');
    const gl = canvas.getContext('webgl2') || canvas.getContext('webgl') || canvas.getContext('experimental-webgl');
    cachedWebGLSupport = Boolean(gl);
    // The probe's own context counts against the browser's limit until it is released
    gl?.getExtension('WEBGL_lose_context')?.loseContext();
  } catch {
    cachedWebGLSupport = false;
  }
  return cachedWebGLSupport;
}

/**
 * Reports viewport device class, prefers-reduced-motion preference, and WebGL availability
 * so 3D scenes gracefully throttle or render static fallbacks.
 */
export function useSceneCapability() {
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth < 768 : false
  );
  const [reducedMotion, setReducedMotion] = useState(() =>
    typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
      : false
  );
  const [webglSupported] = useState(() => checkWebGLSupport());

  useEffect(() => {
    const handleResize = () => {
      setIsMobile(window.innerWidth < 768);
    };
    window.addEventListener('resize', handleResize, { passive: true });

    let mediaQuery = null;
    const handleMotionChange = (e) => setReducedMotion(e.matches);
    if (typeof window.matchMedia === 'function') {
      mediaQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
      mediaQuery.addEventListener('change', handleMotionChange);
    }

    return () => {
      window.removeEventListener('resize', handleResize);
      if (mediaQuery) {
        mediaQuery.removeEventListener('change', handleMotionChange);
      }
    };
  }, []);

  return { isMobile, reducedMotion, webglSupported };
}

