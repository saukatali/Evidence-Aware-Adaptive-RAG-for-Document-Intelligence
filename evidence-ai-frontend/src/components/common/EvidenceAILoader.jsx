import { useEffect, useRef, useState } from 'react';
import AnimatedEvidenceAILogo from './AnimatedEvidenceAILogo';
import EvidenceAIIcon from './EvidenceAIIcon';
import { getLoadingMessage } from './loadingStages';
import './EvidenceAILogo.css';

const AMBIENT_DUST = [
  { top: '9%', left: '12%', size: 2.2, tone: 'silver', delay: '0.1s', dx: '10px', dy: '-12px' },
  { top: '14%', left: '28%', size: 2.8, tone: 'orange', delay: '0.5s', dx: '8px', dy: '10px' },
  { top: '11%', left: '49%', size: 1.8, tone: 'grey', delay: '0.9s', dx: '-6px', dy: '-11px' },
  { top: '15%', left: '71%', size: 2.5, tone: 'silver', delay: '0.3s', dx: '-10px', dy: '9px' },
  { top: '10%', left: '87%', size: 3.0, tone: 'orange', delay: '1.1s', dx: '-9px', dy: '-13px' },
  { top: '21%', left: '8%', size: 2.4, tone: 'orange', delay: '0.7s', dx: '12px', dy: '-8px' },
  { top: '23%', left: '21%', size: 1.8, tone: 'grey', delay: '1.4s', dx: '7px', dy: '-9px' },
  { top: '22%', left: '81%', size: 2.2, tone: 'silver', delay: '0.4s', dx: '-11px', dy: '-10px' },
  { top: '24%', left: '92%', size: 2.6, tone: 'grey', delay: '1.2s', dx: '-8px', dy: '11px' },
  { top: '36%', left: '7%', size: 2.0, tone: 'silver', delay: '0.8s', dx: '9px', dy: '-10px' },
  { top: '44%', left: '11%', size: 3.1, tone: 'orange', delay: '0.2s', dx: '8px', dy: '10px' },
  { top: '56%', left: '6%', size: 2.2, tone: 'grey', delay: '1.5s', dx: '10px', dy: '-11px' },
  { top: '35%', left: '93%', size: 2.9, tone: 'orange', delay: '0.6s', dx: '-9px', dy: '-12px' },
  { top: '48%', left: '89%', size: 2.0, tone: 'silver', delay: '1.0s', dx: '-10px', dy: '9px' },
  { top: '61%', left: '92%', size: 2.4, tone: 'grey', delay: '1.6s', dx: '-8px', dy: '-9px' },
  { top: '74%', left: '10%', size: 2.6, tone: 'silver', delay: '0.4s', dx: '11px', dy: '-10px' },
  { top: '78%', left: '23%', size: 3.0, tone: 'orange', delay: '1.1s', dx: '9px', dy: '10px' },
  { top: '83%', left: '38%', size: 1.9, tone: 'grey', delay: '0.7s', dx: '-7px', dy: '-12px' },
  { top: '87%', left: '54%', size: 2.7, tone: 'orange', delay: '0.3s', dx: '-8px', dy: '-10px' },
  { top: '82%', left: '68%', size: 2.1, tone: 'silver', delay: '1.3s', dx: '-9px', dy: '11px' },
  { top: '76%', left: '84%', size: 3.2, tone: 'orange', delay: '0.9s', dx: '-10px', dy: '-12px' },
  { top: '89%', left: '16%', size: 2.2, tone: 'grey', delay: '1.7s', dx: '8px', dy: '-9px' },
  { top: '91%', left: '78%', size: 2.3, tone: 'silver', delay: '0.5s', dx: '-11px', dy: '-8px' },
];

// Choreography timeline (ms)
const WAKE_END = 720;       // Step 1: Sparrow wakes up & wings begin flapping in place
const TAKEOFF_END = 1020;   // Smooth launch onto circular orbit entry (9 o'clock, θ = π)
const ORBIT_END = 3120;     // Step 2: One exact 360° clockwise circular orbit around EvidenceAI
const LAND_END = 3680;      // Step 3: Decelerate & land precisely in original slot; ring completes
const GLOW_END = 4180;      // Glowing ring & golden burst around settled sparrow before reveal

function easeInOutCubic(t) {
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

function easeOutCubic(t) {
  return 1 - Math.pow(1 - t, 3);
}

function easeInOutSine(t) {
  return -(Math.cos(Math.PI * t) - 1) / 2;
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

/**
 * Full-screen cinematic #030303 dynamic startup splash screen for EvidenceAI.
 * Uses a layered inline SVG sparrow (independent back/mid/front wing <g> groups + body)
 * flying a dynamically calculated 360° circular orbit enclosing the entire EvidenceAI brand:
 *   1. Wake up in its original logo position with staggered wing flapping & golden glow
 *   2. Take off and complete ONE full 360° clockwise orbit with glowing ribbon trail & ring
 *   3. Return precisely to its original slot, settle wings, and form a glowing circular ring around the bird
 *   4. Hold briefly, then smoothly fade out to reveal the dashboard / homepage
 */
export default function EvidenceAILoader({
  id = 'evidenceai-loader',
  progress = 12,
  isReady = false,
  exiting = false,
  replayKey = 0,
  statusText = '',
  className = '',
}) {
  const safeTarget = isReady ? 100 : Math.min(95, Math.max(0, Math.round(progress)));
  const [displayPercent, setDisplayPercent] = useState(Math.min(14, safeTarget));

  const overlayRef = useRef(null);
  const logoAnchorRef = useRef(null);
  const sparrowRef = useRef(null);
  const trailPathRef = useRef(null);
  const trailGlowRef = useRef(null);
  const trailGradRef = useRef(null);
  const ringCircleRef = useRef(null);
  const ringGlowRef = useRef(null);
  const birdRingRef = useRef(null);
  const birdRingGlowRef = useRef(null);
  const sparksGroupRef = useRef(null);
  const landingHaloRef = useRef(null);
  const svgRef = useRef(null);

  const targetRef = useRef(safeTarget);
  const currentRef = useRef(Math.min(14, safeTarget));
  const pctRafRef = useRef(0);

  // Reset visible percentage smoothly whenever replayKey bumps (?intro=1)
  useEffect(() => {
    currentRef.current = Math.min(14, targetRef.current);
  }, [replayKey]);

  // Smooth progress counter animation synchronized to genuine readiness milestones
  useEffect(() => {
    targetRef.current = safeTarget;

    let lastTime = 0;
    const step = (now) => {
      const target = targetRef.current;
      const cur = currentRef.current;
      if (cur >= target) {
        pctRafRef.current = 0;
        return;
      }
      const dt = lastTime ? Math.min(0.12, (now - lastTime) / 1000) : 0.016;
      lastTime = now;
      const delta = target - cur;
      const next = delta <= 0.8 ? target : cur + Math.max(1.1, delta * Math.min(1, dt * 8.5));
      currentRef.current = Math.min(target, next);
      setDisplayPercent(Math.round(currentRef.current));
      if (currentRef.current < target) {
        pctRafRef.current = requestAnimationFrame(step);
      } else {
        pctRafRef.current = 0;
      }
    };

    if (!pctRafRef.current && currentRef.current < safeTarget) {
      pctRafRef.current = requestAnimationFrame(step);
    }

    return () => {
      if (pctRafRef.current) {
        cancelAnimationFrame(pctRafRef.current);
        pctRafRef.current = 0;
      }
    };
  }, [safeTarget, replayKey]);

  // 60 FPS dynamic 360° circular SVG orbit + independent layered wing-beat engine
  // Intentionally runs regardless of OS reduced-motion / calm flags so the startup splash
  // never degrades silently back into a static frozen logo.
  useEffect(() => {
    const overlayEl = overlayRef.current;
    const logoAnchorEl = logoAnchorRef.current;
    const sparrowEl = sparrowRef.current;
    const svgEl = svgRef.current;
    const trailPathEl = trailPathRef.current;
    const trailGlowEl = trailGlowRef.current;
    const trailGradEl = trailGradRef.current;
    const ringEl = ringCircleRef.current;
    const ringGlowEl = ringGlowRef.current;
    const birdRingEl = birdRingRef.current;
    const birdRingGlowEl = birdRingGlowRef.current;
    const sparksEl = sparksGroupRef.current;
    const haloEl = landingHaloRef.current;

    if (!overlayEl || !logoAnchorEl || !sparrowEl || !svgEl) return undefined;

    // Query strictly separate two-wing eagle SVG layers inside the flying sparrow wrapper
    const wingFrontEl = sparrowEl.querySelector('.eagle-wing-front');
    const wingBackEl = sparrowEl.querySelector('.eagle-wing-back');
    const tailEl = sparrowEl.querySelector('.eagle-tail');
    const liftEl = sparrowEl.querySelector('.eagle-lift');

    const lockOrigin = (el, origin) => {
      if (!el) return;
      el.style.transformBox = 'fill-box';
      el.style.transformOrigin = origin;
      el.style.willChange = 'transform';
    };
    lockOrigin(wingFrontEl, '93% 90%');
    lockOrigin(wingBackEl, '18% 93%');
    lockOrigin(tailEl, '85% 9%');
    lockOrigin(liftEl, 'center');

    let geom = null;
    let disposed = false;

    const measureGeometry = () => {
      if (disposed) return;
      const ovRect = overlayEl.getBoundingClientRect();
      const vw = Math.max(ovRect.width, 320);
      const vh = Math.max(ovRect.height, 320);
      const logoRoot = logoAnchorEl.querySelector('.ev-logo-root');
      const slotIcon = logoAnchorEl.querySelector('.ev-icon-img');

      if (!logoRoot || !slotIcon) return;

      const rootRect = logoRoot.getBoundingClientRect();
      const imgRect = slotIcon.getBoundingClientRect();

      const homeX = imgRect.left - ovRect.left + imgRect.width / 2;
      const homeY = imgRect.top - ovRect.top + imgRect.height / 2;
      const birdSize = Math.max(40, imgRect.width || 120);

      // Center of the complete EvidenceAI brand (emblem + wordmark + tagline)
      const cx = rootRect.left - ovRect.left + rootRect.width / 2;
      const cy = rootRect.top - ovRect.top + rootRect.height / 2;

      // Dynamically compute orbit radius enclosing ALL 4 corners of the brand lockup
      const halfLogoW = rootRect.width / 2;
      const halfLogoH = rootRect.height / 2;
      const clearance = vw < 640 ? 18 : vw < 1024 ? 32 : 44;
      const desiredR = Math.max(halfLogoW + clearance, halfLogoH + clearance + 24);

      // Strict viewport boundary clamp so the sparrow never clips off-screen
      const pad = birdSize * 0.54 + 10;
      const maxRx = Math.max(birdSize * 1.4, Math.min(cx - pad, vw - cx - pad));
      const maxRy = Math.max(birdSize * 1.25, Math.min(cy - pad, vh - cy - pad));

      const rx = Math.min(Math.max(halfLogoW + (vw < 640 ? 12 : 28), desiredR), maxRx);
      const ry = maxRy >= rx ? rx : Math.min(Math.max(halfLogoH + 36, desiredR), maxRy);
      const isTrueCircle = Math.abs(rx - ry) <= 18;
      const clampedRx = isTrueCircle ? Math.min(rx, ry) : rx;
      const clampedRy = isTrueCircle ? clampedRx : ry;

      // Ramanujan ellipse circumference (exact 2πr when clampedRx === clampedRy)
      const h = Math.pow(clampedRx - clampedRy, 2) / Math.pow(clampedRx + clampedRy, 2);
      const circ = Math.PI * (clampedRx + clampedRy) * (1 + (3 * h) / (10 + Math.sqrt(4 - 3 * h)));

      // Tight circular ring forming around the landed sparrow at (homeX, homeY)
      const birdRingR = birdSize * 0.62;
      const birdRingCirc = Math.PI * 2 * birdRingR;

      svgEl.setAttribute('viewBox', `0 0 ${vw} ${vh}`);
      svgEl.setAttribute('width', `${vw}`);
      svgEl.setAttribute('height', `${vh}`);

      const ringTransform = `rotate(-180 ${cx.toFixed(1)} ${cy.toFixed(1)})`;
      if (ringEl) {
        ringEl.setAttribute('cx', `${cx.toFixed(1)}`);
        ringEl.setAttribute('cy', `${cy.toFixed(1)}`);
        ringEl.setAttribute('rx', `${clampedRx.toFixed(1)}`);
        ringEl.setAttribute('ry', `${clampedRy.toFixed(1)}`);
        ringEl.setAttribute('transform', ringTransform);
        ringEl.style.strokeDasharray = `${circ.toFixed(1)}`;
      }
      if (ringGlowEl) {
        ringGlowEl.setAttribute('cx', `${cx.toFixed(1)}`);
        ringGlowEl.setAttribute('cy', `${cy.toFixed(1)}`);
        ringGlowEl.setAttribute('rx', `${clampedRx.toFixed(1)}`);
        ringGlowEl.setAttribute('ry', `${clampedRy.toFixed(1)}`);
        ringGlowEl.setAttribute('transform', ringTransform);
        ringGlowEl.style.strokeDasharray = `${circ.toFixed(1)}`;
      }

      const birdRingTransform = `rotate(-90 ${homeX.toFixed(1)} ${homeY.toFixed(1)})`;
      if (birdRingEl) {
        birdRingEl.setAttribute('cx', `${homeX.toFixed(1)}`);
        birdRingEl.setAttribute('cy', `${homeY.toFixed(1)}`);
        birdRingEl.setAttribute('r', `${birdRingR.toFixed(1)}`);
        birdRingEl.setAttribute('transform', birdRingTransform);
        birdRingEl.style.strokeDasharray = `${birdRingCirc.toFixed(1)}`;
      }
      if (birdRingGlowEl) {
        birdRingGlowEl.setAttribute('cx', `${homeX.toFixed(1)}`);
        birdRingGlowEl.setAttribute('cy', `${homeY.toFixed(1)}`);
        birdRingGlowEl.setAttribute('r', `${birdRingR.toFixed(1)}`);
        birdRingGlowEl.setAttribute('transform', birdRingTransform);
        birdRingGlowEl.style.strokeDasharray = `${birdRingCirc.toFixed(1)}`;
      }

      // Keep inner SVG proportional to 120:100 eagle viewBox
      sparrowEl.style.width = `${birdSize}px`;
      sparrowEl.style.height = `${Math.round((birdSize * 100) / 120)}px`;
      const innerSvg = sparrowEl.querySelector('svg');
      if (innerSvg) {
        innerSvg.setAttribute('width', `${birdSize}`);
        innerSvg.setAttribute('height', `${Math.round((birdSize * 100) / 120)}`);
      }

      geom = {
        vw,
        vh,
        cx,
        cy,
        homeX,
        homeY,
        birdSize,
        rx: clampedRx,
        ry: clampedRy,
        circ,
        birdRingR,
        birdRingCirc,
        orbitStartX: cx - clampedRx,
        orbitStartY: cy,
        rootWidth: rootRect.width,
        rootHeight: rootRect.height,
      };
    };

    measureGeometry();
    window.addEventListener('resize', measureGeometry);
    document.fonts?.ready?.then(() => {
      if (!disposed) measureGeometry();
    });

    const trailPoints = [];
    const sparkNodes = sparksEl ? Array.from(sparksEl.children) : [];
    const sparkState = sparkNodes.map(() => ({ x: 0, y: 0, vx: 0, vy: 0, life: 0, maxLife: 0.45, r: 2 }));
    let sparkCursor = 0;
    let lastSparkTime = 0;
    let startTs = 0;
    let lastFrameTs = 0;
    let rafId = 0;

    const frame = (now) => {
      if (!startTs) startTs = now;
      const dt = lastFrameTs ? Math.min(0.05, Math.max(0.004, (now - lastFrameTs) / 1000)) : 0.016;
      lastFrameTs = now;
      if (!geom) measureGeometry();
      if (!geom) {
        rafId = requestAnimationFrame(frame);
        return;
      }

      const elapsed = now - startTs;
      if (elapsed < 1200) {
        const logoRoot = logoAnchorEl.querySelector('.ev-logo-root');
        if (logoRoot) {
          const rect = logoRoot.getBoundingClientRect();
          if (Math.abs(rect.width - geom.rootWidth) > 0.8 || Math.abs(rect.height - geom.rootHeight) > 0.8) {
            measureGeometry();
          }
        }
      }

      const { cx, cy, homeX, homeY, birdSize, rx, ry, circ, birdRingCirc, orbitStartX, orbitStartY } = geom;

      let phaseLabel = 'wakeup';
      let x = homeX;
      let y = homeY;
      let opacity = 1;
      let flapAmp = 0;
      let flapFreqHz = 2.6;
      let bankTilt = 0;
      let scaleBoost = 1;
      let glowRadius = 10;
      let glowAlpha = 0.28;
      let trailOpacity = 0;
      let ringProgress = 0;
      let ringFade = 0;
      let birdRingProgress = 0;
      let birdRingOpacity = 0;
      let haloOpacity = 0;
      let haloScale = 0.8;
      let orbitAngleDeg = 0;
      let isFlying = false;

      if (elapsed <= WAKE_END) {
        // STEP 1: Sparrow wakes up — fades into view, wings begin flapping, golden glow appears
        phaseLabel = 'wakeup';
        const p = elapsed / WAKE_END;
        opacity = easeOutCubic(Math.min(1, p / 0.5));
        flapAmp = easeInOutSine(Math.max(0, (p - 0.1) / 0.9)) * 0.82;
        flapFreqHz = 2.3 + p * 1.4;
        y = homeY - Math.sin(p * Math.PI * 0.5) * 3;
        glowRadius = lerp(5, 20, p);
        glowAlpha = lerp(0.16, 0.58, p);
        bankTilt = -4 * Math.sin(p * Math.PI);
      } else if (elapsed <= TAKEOFF_END) {
        // Smooth takeoff arc from original slot to the orbit's 9 o'clock entry
        phaseLabel = 'takeoff';
        const p = (elapsed - WAKE_END) / (TAKEOFF_END - WAKE_END);
        const ep = easeInOutCubic(p);
        const arcLift = Math.sin(p * Math.PI) * 18;
        x = lerp(homeX, orbitStartX, ep);
        y = lerp(homeY - 3, orbitStartY, ep) - arcLift;
        flapAmp = lerp(0.82, 1.0, ep);
        flapFreqHz = 4.2;
        bankTilt = lerp(-4, -14, ep);
        scaleBoost = lerp(1.0, 0.94, ep);
        glowRadius = 22;
        glowAlpha = 0.65;
        trailOpacity = ep * 0.9;
        isFlying = true;
      } else if (elapsed <= ORBIT_END) {
        // STEP 2: ONE exact full 360° clockwise circular orbit around the complete EvidenceAI text
        phaseLabel = 'orbit';
        const p = (elapsed - TAKEOFF_END) / (ORBIT_END - TAKEOFF_END);
        const ep = easeInOutSine(p);
        orbitAngleDeg = ep * 360;
        const theta = Math.PI + ep * Math.PI * 2; // π -> 3π (Left -> Top -> Right -> Bottom -> Left)
        x = cx + Math.cos(theta) * rx;
        y = cy + Math.sin(theta) * ry;

        const vyNorm = Math.cos(theta);
        bankTilt = -12 + (vyNorm + 1) * 11;
        scaleBoost = 0.92 + 0.08 * Math.sin(p * Math.PI);
        flapAmp = 1.05;
        flapFreqHz = 4.4;
        glowRadius = 24;
        glowAlpha = 0.7;
        trailOpacity = 0.96;
        ringProgress = ep;
        ringFade = 0.9;
        isFlying = true;
      } else if (elapsed <= LAND_END) {
        // STEP 3A: Decelerate, return precisely to original logo slot, wings slow down & stop
        phaseLabel = 'landing';
        orbitAngleDeg = 360;
        const p = (elapsed - ORBIT_END) / (LAND_END - ORBIT_END);
        const ep = easeOutCubic(p);
        const arcDrop = Math.sin(p * Math.PI) * 10;
        x = lerp(orbitStartX, homeX, ep);
        y = lerp(orbitStartY, homeY, ep) + arcDrop * 0.4;
        flapAmp = (1.0 - ep) * 1.0;
        flapFreqHz = lerp(4.4, 1.8, ep);
        bankTilt = lerp(-12, 0, ep);
        scaleBoost = lerp(0.92, 1.0, ep);
        glowRadius = lerp(24, 28, ep);
        glowAlpha = lerp(0.7, 0.76, ep);
        trailOpacity = (1 - ep) * 0.8;
        ringProgress = 1;
        ringFade = lerp(0.9, 0.25, ep);
        // Glowing circular ring begins forming directly around the returning sparrow
        birdRingProgress = easeOutCubic(Math.max(0, (p - 0.15) / 0.85));
        birdRingOpacity = Math.min(0.95, p * 1.25);
        haloOpacity = ep * 0.9;
        haloScale = lerp(0.72, 1.15, ep);
        isFlying = p < 0.72;
      } else {
        // STEP 3B: Landed cleanly — circular ring completes & golden glow pulses before reveal
        phaseLabel = 'glow';
        orbitAngleDeg = 360;
        const p = Math.min(1, (elapsed - LAND_END) / (GLOW_END - LAND_END));
        x = homeX;
        y = homeY;
        flapAmp = 0;
        bankTilt = 0;
        scaleBoost = 1;
        const pulse = Math.sin(p * Math.PI);
        glowRadius = 14 + pulse * 20;
        glowAlpha = 0.36 + pulse * 0.46;
        trailOpacity = 0;
        ringProgress = 1;
        ringFade = Math.max(0, 0.25 * (1 - p));
        birdRingProgress = 1;
        birdRingOpacity = 0.92 * (1 - p * 0.45);
        haloOpacity = pulse * 0.82;
        haloScale = lerp(1.06, 1.42, p);
      }

      overlayEl.dataset.introPhase = phaseLabel;
      overlayEl.dataset.orbitAngle = `${Math.round(orbitAngleDeg)}`;

      // Graceful two-wing eagle glide beat during the 360° orbit (no distorted flip)
      const sec = elapsed / 1000;
      const omega = Math.PI * 2 * (flapFreqHz * 0.45);
      const waveF = Math.cos(sec * omega);
      const waveB = Math.cos(sec * omega + 0.42);
      const rotF = lerp(0, waveF * 16, flapAmp);
      const syF = lerp(1.0, 1.0 + waveF * 0.16, flapAmp);
      const rotB = lerp(0, -waveB * 14, flapAmp);
      const syB = lerp(1.0, 1.0 - waveB * 0.12, flapAmp);
      const bodyLift = waveF * 2.5 * flapAmp;

      if (wingFrontEl) {
        wingFrontEl.style.transform = `rotate(${rotF.toFixed(2)}deg) scaleY(${syF.toFixed(3)})`;
      }
      if (wingBackEl) {
        wingBackEl.style.transform = `rotate(${rotB.toFixed(2)}deg) scaleY(${syB.toFixed(3)})`;
      }
      if (tailEl) {
        tailEl.style.transform = `rotate(${(-waveF * 4.5 * flapAmp).toFixed(2)}deg)`;
      }
      if (liftEl) {
        liftEl.style.transform = `translateY(${bodyLift.toFixed(2)}px)`;
      }

      // Position flying eagle precisely relative to its center (120:100 aspect)
      const leftPos = x - birdSize * 0.5;
      const topPos = y - (birdSize * 100) / 240;
      sparrowEl.style.opacity = `${opacity}`;
      sparrowEl.style.transform =
        `translate3d(${leftPos.toFixed(2)}px, ${topPos.toFixed(2)}px, 0) ` +
        `rotate(${bankTilt.toFixed(2)}deg) scale(${scaleBoost.toFixed(3)})`;
      sparrowEl.style.filter =
        `drop-shadow(0 0 ${glowRadius.toFixed(1)}px rgba(255, 128, 42, ${glowAlpha.toFixed(2)})) ` +
        `drop-shadow(0 0 ${(glowRadius * 0.45).toFixed(1)}px rgba(255, 208, 108, ${(glowAlpha * 0.65).toFixed(2)}))`;

      // Golden landing glow halo directly behind settled sparrow
      if (haloEl) {
        haloEl.style.opacity = `${haloOpacity.toFixed(3)}`;
        haloEl.style.transform = `translate3d(${(homeX - birdSize * 0.92).toFixed(1)}px, ${(homeY - birdSize * 0.92).toFixed(1)}px, 0) scale(${haloScale.toFixed(3)})`;
        haloEl.style.width = `${birdSize * 1.84}px`;
        haloEl.style.height = `${birdSize * 1.84}px`;
      }

      // Outer 360° circular orbit ring sweeping in lockstep with sparrow
      const dashOffset = Math.max(0, circ * (1 - ringProgress));
      if (ringEl) {
        ringEl.style.strokeDashoffset = `${dashOffset.toFixed(1)}`;
        ringEl.style.opacity = `${ringFade.toFixed(3)}`;
      }
      if (ringGlowEl) {
        ringGlowEl.style.strokeDashoffset = `${dashOffset.toFixed(1)}`;
        ringGlowEl.style.opacity = `${(ringFade * 0.55).toFixed(3)}`;
      }

      // Tight glowing circular ring forming around the landed sparrow
      const birdDashOffset = Math.max(0, birdRingCirc * (1 - birdRingProgress));
      if (birdRingEl) {
        birdRingEl.style.strokeDashoffset = `${birdDashOffset.toFixed(1)}`;
        birdRingEl.style.opacity = `${birdRingOpacity.toFixed(3)}`;
      }
      if (birdRingGlowEl) {
        birdRingGlowEl.style.strokeDashoffset = `${birdDashOffset.toFixed(1)}`;
        birdRingGlowEl.style.opacity = `${(birdRingOpacity * 0.55).toFixed(3)}`;
      }

      // Tapering golden flight ribbon trail behind sparrow with dynamic head->tail gradient
      if (isFlying) {
        trailPoints.push({ x, y });
        if (trailPoints.length > 26) trailPoints.shift();
      } else if (trailPoints.length > 0) {
        trailPoints.shift();
      }

      let dAttr = '';
      if (trailPoints.length >= 2) {
        const tail = trailPoints[0];
        const head = trailPoints[trailPoints.length - 1];
        if (trailGradEl) {
          trailGradEl.setAttribute('x1', tail.x.toFixed(1));
          trailGradEl.setAttribute('y1', tail.y.toFixed(1));
          trailGradEl.setAttribute('x2', head.x.toFixed(1));
          trailGradEl.setAttribute('y2', head.y.toFixed(1));
        }
        dAttr = `M ${tail.x.toFixed(1)} ${tail.y.toFixed(1)}`;
        for (let i = 1; i < trailPoints.length; i++) {
          dAttr += ` L ${trailPoints[i].x.toFixed(1)} ${trailPoints[i].y.toFixed(1)}`;
        }
      }
      if (trailPathEl) {
        trailPathEl.setAttribute('d', dAttr);
        trailPathEl.style.opacity = `${trailOpacity.toFixed(3)}`;
      }
      if (trailGlowEl) {
        trailGlowEl.setAttribute('d', dAttr);
        trailGlowEl.style.opacity = `${(trailOpacity * 0.6).toFixed(3)}`;
      }

      // Subtle drifting golden ember sparks
      if (isFlying && now - lastSparkTime > 42 && sparkNodes.length > 0) {
        lastSparkTime = now;
        const s = sparkState[sparkCursor % sparkNodes.length];
        sparkCursor += 1;
        s.x = x + (Math.random() - 0.5) * 14;
        s.y = y + (Math.random() - 0.5) * 14;
        s.vx = (Math.random() - 0.5) * 16;
        s.vy = (Math.random() - 0.5) * 16 - 4;
        s.life = 0.001;
        s.maxLife = 0.42 + Math.random() * 0.25;
        s.r = 1.4 + Math.random() * 1.9;
      }

      for (let i = 0; i < sparkNodes.length; i++) {
        const node = sparkNodes[i];
        const s = sparkState[i];
        if (s.life > 0) {
          s.life += dt;
          if (s.life >= s.maxLife) {
            s.life = 0;
            node.setAttribute('opacity', '0');
          } else {
            s.x += s.vx * dt;
            s.y += s.vy * dt;
            const alpha = (1 - s.life / s.maxLife) * 0.85;
            node.setAttribute('cx', s.x.toFixed(1));
            node.setAttribute('cy', s.y.toFixed(1));
            node.setAttribute('r', (s.r * (0.5 + 0.5 * (1 - s.life / s.maxLife))).toFixed(2));
            node.setAttribute('opacity', alpha.toFixed(2));
          }
        }
      }

      if (elapsed < GLOW_END + 600) {
        rafId = requestAnimationFrame(frame);
      } else {
        sparrowEl.style.filter =
          'drop-shadow(0 0 14px rgba(255, 112, 36, 0.36)) drop-shadow(0 0 6px rgba(255, 198, 96, 0.22))';
      }
    };

    rafId = requestAnimationFrame(frame);

    return () => {
      disposed = true;
      cancelAnimationFrame(rafId);
      window.removeEventListener('resize', measureGeometry);
    };
  }, [replayKey]);

  const effectivePercent = isReady && exiting ? 100 : Math.min(displayPercent, isReady ? 100 : 95);
  const message = statusText || getLoadingMessage(effectivePercent, isReady && effectivePercent >= 96);

  return (
    <div
      ref={overlayRef}
      id={id}
      data-intro-phase={exiting ? 'exiting' : 'wakeup'}
      data-orbit-angle="0"
      className={[
        'ev-loader-overlay',
        exiting ? 'ev-loader-overlay--exiting' : '',
        className,
      ]
        .filter(Boolean)
        .join(' ')}
      role="status"
      aria-live="polite"
      aria-label={`EvidenceAI loading ${effectivePercent}%`}
    >
      <div className="ev-loader-ambient" aria-hidden="true" />
      <div className="ev-loader-dust" aria-hidden="true">
        {AMBIENT_DUST.map((dot, idx) => (
          <span
            key={idx}
            className={`ev-loader-dust-dot ev-loader-dust-dot--${dot.tone}`}
            style={{
              top: dot.top,
              left: dot.left,
              width: `${dot.size}px`,
              height: `${dot.size}px`,
              animationDelay: dot.delay,
              '--d-x': dot.dx,
              '--d-y': dot.dy,
            }}
          />
        ))}
      </div>

      {/* Full-viewport SVG circular orbit, golden flight trail, landing bird ring & ember sparks */}
      <div className="ev-flight-layer" aria-hidden="true">
        <svg ref={svgRef} className="ev-flight-svg" preserveAspectRatio="none">
          <defs>
            <linearGradient
              ref={trailGradRef}
              id="evFlightTrailGrad"
              gradientUnits="userSpaceOnUse"
              x1="0"
              y1="0"
              x2="100"
              y2="0"
            >
              <stop offset="0%" stopColor="#ff641f" stopOpacity="0" />
              <stop offset="48%" stopColor="#ff8a32" stopOpacity="0.62" />
              <stop offset="85%" stopColor="#ffcf70" stopOpacity="0.96" />
              <stop offset="100%" stopColor="#fff4d6" stopOpacity="1" />
            </linearGradient>
            <linearGradient id="evFlightRingGrad" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#ff641f" stopOpacity="0.72" />
              <stop offset="50%" stopColor="#ffc82c" stopOpacity="0.94" />
              <stop offset="100%" stopColor="#ff5728" stopOpacity="0.78" />
            </linearGradient>
            <filter id="evFlightGlow" x="-40%" y="-40%" width="180%" height="180%">
              <feGaussianBlur stdDeviation="5" result="blur" />
              <feMerge>
                <feMergeNode in="blur" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          </defs>

          {/* Outer 360° circular orbit ring enclosing the entire EvidenceAI brand */}
          <ellipse
            ref={ringGlowRef}
            className="ev-flight-ring-glow"
            fill="none"
            stroke="url(#evFlightRingGrad)"
            strokeWidth="4.5"
            strokeLinecap="round"
            opacity="0"
          />
          <ellipse
            ref={ringCircleRef}
            className="ev-flight-ring"
            fill="none"
            stroke="url(#evFlightRingGrad)"
            strokeWidth="1.6"
            strokeLinecap="round"
            opacity="0"
          />

          {/* Tight glowing circular ring forming around the sparrow upon landing */}
          <circle
            ref={birdRingGlowRef}
            className="ev-flight-bird-ring-glow"
            fill="none"
            stroke="url(#evFlightRingGrad)"
            strokeWidth="5"
            strokeLinecap="round"
            opacity="0"
          />
          <circle
            ref={birdRingRef}
            className="ev-flight-bird-ring"
            fill="none"
            stroke="url(#evFlightRingGrad)"
            strokeWidth="1.8"
            strokeLinecap="round"
            opacity="0"
          />

          {/* Tapering golden flight ribbon trail behind the sparrow */}
          <path
            ref={trailGlowRef}
            className="ev-flight-trail-glow"
            fill="none"
            stroke="url(#evFlightTrailGrad)"
            strokeWidth="10"
            strokeLinecap="round"
            strokeLinejoin="round"
            filter="url(#evFlightGlow)"
            opacity="0"
          />
          <path
            ref={trailPathRef}
            className="ev-flight-trail"
            fill="none"
            stroke="url(#evFlightTrailGrad)"
            strokeWidth="2.8"
            strokeLinecap="round"
            strokeLinejoin="round"
            opacity="0"
          />

          {/* Trailing ember sparks */}
          <g ref={sparksGroupRef}>
            {Array.from({ length: 12 }).map((_, i) => (
              <circle
                key={i}
                r="2"
                cx="0"
                cy="0"
                fill={i % 2 === 0 ? '#ffcf70' : '#ff7b2d'}
                opacity="0"
              />
            ))}
          </g>
        </svg>

        {/* Radiant golden burst halo when sparrow lands */}
        <span ref={landingHaloRef} className="ev-flight-landing-halo" />

        {/* Layered inline SVG sparrow with independently JS-animated back/mid/front wings */}
        <span ref={sparrowRef} className="ev-flight-sparrow">
          <EvidenceAIIcon size={120} flying={false} className="ev-flight-sparrow-svg" />
        </span>
      </div>

      <div className="ev-loader-stage ev-loader-stage--flight">
        <div className="ev-loader-halo-core" aria-hidden="true" />
        <div ref={logoAnchorRef} className="ev-loader-logo-anchor">
          <AnimatedEvidenceAILogo variant="full" size="xl" cinematic />
        </div>

        <div className="ev-loader-progress-shell">
          <div className="ev-loader-status-row">
            <span className="ev-loader-status-text">{message}</span>
            <span className="ev-loader-percent">{effectivePercent}%</span>
          </div>
          <div
            className="ev-loader-track"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={effectivePercent}
          >
            <div className="ev-loader-fill" style={{ width: `${effectivePercent}%` }} />
            <span
              className="ev-loader-tip"
              style={{
                left: `${effectivePercent}%`,
                opacity: effectivePercent > 2 ? 1 : 0,
              }}
              aria-hidden="true"
            />
          </div>
        </div>
      </div>
    </div>
  );
}
