const loadScript = (src) =>
  new Promise((resolve, reject) => {
    const el = document.createElement('script');
    el.src = src;
    el.async = false;
    el.onload = resolve;
    el.onerror = () => {
      el.remove();
      reject(new Error(`Could not load ${src}`));
    };
    document.head.append(el);
  });

let pending = null;

/**
 * Loads the self-hosted GSAP and ScrollTrigger once, the first time the homepage opens. If a file
 * is missing the homepage still works: initLanding falls back to showing everything at once.
 */
export function loadGsap() {
  if (window.gsap && window.ScrollTrigger) return Promise.resolve();
  pending ??= Promise.all([
    loadScript('/vendor/gsap.min.js'),
    loadScript('/vendor/ScrollTrigger.min.js'),
  ]).catch((err) => {
    pending = null;
    console.warn(err.message);
  });
  return pending;
}
