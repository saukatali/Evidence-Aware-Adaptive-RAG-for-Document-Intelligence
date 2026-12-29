/**
 * EvidenceAI cinematic loading stages, honest readiness computation,
 * and deterministic particle convergence & stardust halo vectors.
 */

export const LOADER_MESSAGES = [
  'Initializing EvidenceAI...',
  'Loading application resources...',
  'Preparing document intelligence...',
  'Preparing dashboard...',
  'Almost ready...',
];

export const REVEAL_DURATION_MS = 4000;
export const EXIT_FADE_MS = 720;
export const BOOT_FAILSAFE_MS = 7500;

export const FONT_PRELOAD_SPECS = [
  '700 1em "Manrope"',
  '800 1em "Manrope"',
  '400 1em "Inter"',
  '500 1em "Inter"',
  '600 1em "Inter"',
  '700 1em "Inter"',
];

const STAGE_THRESHOLDS = [
  { max: 24, message: LOADER_MESSAGES[0] },
  { max: 50, message: LOADER_MESSAGES[1] },
  { max: 76, message: LOADER_MESSAGES[2] },
  { max: 96, message: LOADER_MESSAGES[3] },
];

/**
 * Computes genuine integer progress (0..100) from real readiness milestones.
 * Never reports 100 (or fake high progress) until real milestones complete.
 */
export function computeMilestonePercent(milestones, isReady = false) {
  if (isReady) return 100;

  let total = 10;
  if (milestones?.domMounted) total += 8;
  if (milestones?.fontsReady) total += 20;
  if (milestones?.engineReady) total += 24;
  if (milestones?.particlesOrAuthReady) total += 22;
  if (milestones?.interactiveReady) total += 11;

  return Math.min(95, total);
}

/**
 * Maps current progress percentage and readiness state to a user-facing stage message.
 */
export function getLoadingMessage(percent, isReady = false) {
  if (isReady || percent >= 96) {
    return LOADER_MESSAGES[4];
  }
  for (const stage of STAGE_THRESHOLDS) {
    if (percent < stage.max) {
      return stage.message;
    }
  }
  return LOADER_MESSAGES[3];
}

/**
 * Returns deterministic convergence offset & subtle post-reveal float vectors
 * so particles emerge from dispersed directions and settle into exact circular coordinates.
 */
export function getParticleMotion(particle, index) {
  const cx = Number(particle.cx) || 50;
  const cy = Number(particle.cy) || 50;
  const dxFromCenter = cx - 50;
  const dyFromCenter = cy - 50;
  const theta = Math.atan2(dyFromCenter, dxFromCenter);
  const swirl = ((index % 7) - 3) * 0.24;
  const distance = 36 + (index % 9) * 7.8;

  const dx = +(Math.cos(theta + swirl) * distance).toFixed(1);
  const dy = +(Math.sin(theta + swirl) * distance).toFixed(1);
  const floatY = +(((index % 2 === 0 ? -1 : 1) * (0.75 + (index % 4) * 0.3))).toFixed(2);
  const floatDelay = +(1.35 + (index % 11) * 0.14).toFixed(2);

  return {
    dx: `${dx}px`,
    dy: `${dy}px`,
    floatY: `${floatY}px`,
    floatDelay: `${floatDelay}s`,
  };
}

/**
 * Generates deterministic circular halo micro-particles for depth formation
 * around the signature emblem while keeping the document clear inside.
 */
function buildFormationStardust(count = 128) {
  const particles = [];
  let state = 73197;
  const rand = () => {
    state = (state * 1664525 + 1013904223) >>> 0;
    return state / 4294967296;
  };

  for (let i = 0; i < count; i++) {
    const angle = (i / count) * Math.PI * 2 + (rand() - 0.5) * 0.18;
    const radiusRing = 31.5 + Math.pow(rand(), 0.72) * 19.5;
    const cx = +(50 + Math.cos(angle) * radiusRing).toFixed(2);
    const cy = +(50 + Math.sin(angle) * radiusRing * 0.96).toFixed(2);

    if (cx > 26.5 && cx < 75.5 && cy > 21.5 && cy < 78.5) {
      continue;
    }

    const colorPick = rand();
    const tone = colorPick > 0.79 ? 'orange' : colorPick > 0.48 ? 'light' : 'grey';
    const r = +(0.38 + rand() * (tone === 'orange' ? 0.72 : 0.62)).toFixed(2);
    const depth = +(0.32 + rand() * 0.56).toFixed(2);
    const delay = +(0.08 + rand() * 0.68).toFixed(2);

    particles.push({ cx, cy, r, tone, depth, delay });
  }

  return particles;
}

export const FORMATION_STARDUST = buildFormationStardust(148);
