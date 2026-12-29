/**
 * Decides between 'full' and 'calm' motion before the homepage is painted: an address parameter
 * wins, then the visitor's saved choice, then the operating system's reduced-motion setting.
 */
export function settleMotionMode() {
  const root = document.documentElement;
  const asked = /[?&]motion=(full|calm)/.exec(window.location.search);
  let saved = null;
  try {
    saved = localStorage.getItem('evidence-motion');
  } catch {
    // storage is blocked: fall through to the system setting
  }

  let mode;
  let from = 'choice';
  if (asked) mode = asked[1];
  else if (saved === 'full' || saved === 'calm') mode = saved;
  else {
    mode = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'calm' : 'full';
    from = 'system';
  }
  root.dataset.motion = mode;
  root.dataset.motionFrom = from;

  return () => {
    delete root.dataset.motion;
    delete root.dataset.motionFrom;
  };
}
