import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { EMBLEM_PARTICLES } from '../src/components/common/logoParticles.js';
import {
  FORMATION_STARDUST,
  LOADER_MESSAGES,
  REVEAL_DURATION_MS,
  computeMilestonePercent,
  getLoadingMessage,
  getParticleMotion,
} from '../src/components/common/loadingStages.js';

const rootDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (relPath) => fs.readFileSync(path.join(rootDir, relPath), 'utf8');

test('All five required brand asset files exist with valid transparent PNG mark and embedded SVGs', () => {
  const fullSvg = read('public/evidenceai-full-logo.svg');
  const iconSvg = read('public/evidenceai-icon.svg');
  const navbarSvg = read('public/evidenceai-navbar-logo.svg');
  const faviconSvg = read('public/evidenceai-favicon.svg');
  const transparentPng = fs.readFileSync(path.join(rootDir, 'public/evidenceai-logo-transparent.png'));

  assert.ok(transparentPng.length > 10000, 'evidenceai-logo-transparent.png exists and is non-empty');
  assert.equal(transparentPng.subarray(0, 8).toString('hex'), '89504e470d0a1a0a', 'PNG magic bytes are valid');

  for (const [name, svg] of [
    ['evidenceai-full-logo.svg', fullSvg],
    ['evidenceai-icon.svg', iconSvg],
    ['evidenceai-navbar-logo.svg', navbarSvg],
    ['evidenceai-favicon.svg', faviconSvg],
  ]) {
    assert.match(svg, /^<svg\b[^>]*xmlns="http:\/\/www\.w3\.org\/2000\/svg"/, `${name} starts with valid SVG root`);
    assert.match(svg, /<\/svg>\s*$/, `${name} closes SVG cleanly`);
    assert.match(svg, /<image\s+href="data:image\/png;base64,/, `${name} embeds the new logo PNG mark`);
  }

  assert.match(fullSvg, /id="ev-full-mark"/);
  assert.match(fullSvg, /id="ev-full-wordmark"/);
  assert.match(fullSvg, /id="ev-full-tagline"/);
  assert.match(iconSvg, /id="ev-icon-mark"/);
  assert.match(navbarSvg, /id="ev-nav-mark"/);
  assert.match(fullSvg, /#FF5728/i);
  assert.match(navbarSvg, /#FF5728/i);

  assert.doesNotMatch(fullSvg, /<rect\b/, 'evidenceai-full-logo.svg is transparent');
  assert.doesNotMatch(iconSvg, /<rect\b/, 'evidenceai-icon.svg is transparent');
  assert.doesNotMatch(navbarSvg, /<rect\b/, 'evidenceai-navbar-logo.svg is transparent');

  assert.match(fullSvg, /Evidence<tspan[^>]*>AI<\/tspan>/);
  assert.match(fullSvg, /EVIDENCE-AWARE DOCUMENT INTELLIGENCE/);
  assert.match(navbarSvg, /Evidence<tspan[^>]*>AI<\/tspan>/);
  assert.doesNotMatch(navbarSvg, /EVIDENCE-AWARE DOCUMENT INTELLIGENCE/);
  assert.doesNotMatch(iconSvg, /<text\b/);

  assert.doesNotMatch(faviconSvg, /<rect\b/, 'evidenceai-favicon.svg is transparent');
});

test('index.html references /evidenceai-favicon.svg', () => {
  const indexHtml = read('index.html');
  assert.match(indexHtml, /<link\s+rel="icon"\s+type="image\/svg\+xml"\s+href="\/evidenceai-favicon\.svg(?:\?[^"]*)?"\s*\/>/);
});

test('Reusable React components implement the new logo mark, animations, and project wiring', () => {
  const iconComp = read('src/components/common/EvidenceAIIcon.jsx');
  const logoComp = read('src/components/common/EvidenceAILogo.jsx');
  const animComp = read('src/components/common/AnimatedEvidenceAILogo.jsx');
  const logoCss = read('src/components/common/EvidenceAILogo.css');
  const logoWrapper = read('src/components/common/Logo.jsx');
  const authShell = read('src/components/auth/AuthShell.jsx');
  const sidebar = read('src/components/layout/Sidebar.jsx');
  const appJsx = read('src/App.jsx');

  assert.match(iconComp, /<svg\b[\s\S]*eagle-svg/, 'EvidenceAIIcon renders the flying eagle inline SVG');
  assert.match(iconComp, /viewBox="0 0 120 100"/);
  assert.match(iconComp, /eagle-wing-back/);
  assert.match(iconComp, /eagle-tail/);
  assert.match(iconComp, /eagle-body/);
  assert.match(iconComp, /eagle-wing-front/);
  assert.match(iconComp, /ev-icon-img/);
  assert.match(logoComp, /EVIDENCE-AWARE DOCUMENT INTELLIGENCE/);
  assert.match(animComp, /<EvidenceAILogo[\s\S]*animated/);

  assert.match(logoCss, /@keyframes eagle-flap-front/);
  assert.match(logoCss, /@keyframes eagle-flap-back/);
  assert.match(logoCss, /@keyframes eagle-body-lift/);
  assert.match(logoCss, /@keyframes eagle-shadow-glow/);
  assert.match(logoCss, /transform-box:\s*fill-box/);
  assert.match(logoCss, /@keyframes evPhoenixReveal/);
  assert.match(logoCss, /@keyframes evPhoenixGlow/);
  assert.match(logoCss, /@keyframes evTextReveal/);
  assert.match(logoCss, /@keyframes evAiSweep/);
  assert.match(logoCss, /@keyframes evTaglineReveal/);
  assert.match(logoCss, /prefers-reduced-motion:\s*reduce/);

  assert.match(logoWrapper, /EvidenceAILogo/);
  assert.match(sidebar, /<Logo\s+collapsed=\{isMini\}/);
  assert.match(authShell, /<EvidenceAILogo\s+variant="navbar"\s+size="md"/);
  assert.match(appJsx, /<LoadingProvider>/);
  assert.doesNotMatch(appJsx, /<EvidenceAILoader/, 'App.jsx does not render a duplicate splash loader');
});

test('Homepage navbar stays 44px compact mostly static while unified EvidenceAILoader renders #intro-veil', () => {
  const landingHtml = read('src/landing/landing.html');
  const landingCss = read('src/landing/landing.css');
  const landingJsx = read('src/landing/Landing.jsx');
  const initLandingJs = read('src/landing/initLanding.js');
  const logoCss = read('src/components/common/EvidenceAILogo.css');
  const loaderJsx = read('src/components/common/EvidenceAILoader.jsx');
  const loadingCtx = read('src/context/LoadingContext.jsx');

  assert.doesNotMatch(landingHtml, /<div id="intro-veil"/);
  assert.match(landingHtml, /<nav id="navbar"[\s\S]*?<a class="brand brand--navbar" href="#hero"/);
  assert.match(landingHtml, /<svg class="brand-svg brand-logo-img eagle-svg eagle-svg--flying" viewBox="0 0 120 100" width="44" height="44"/);
  assert.match(landingHtml, /<svg class="brand-svg brand-logo-img eagle-svg" viewBox="0 0 120 100" width="42" height="42"/);
  assert.match(landingHtml, /href="#platform" data-nav="platform"/);
  assert.match(landingHtml, /href="#architecture" data-nav="architecture"/);
  assert.match(landingHtml, /href="#evidence" data-nav="evidence"/);
  assert.match(landingHtml, /href="#workspace" data-nav="workspace"/);

  assert.match(landingCss, /--nav-h:\s*70px/);
  assert.match(landingCss, /\.brand-svg\s*\{[\s\S]*width:\s*44px;[\s\S]*height:\s*44px;/);
  assert.match(landingCss, /@media \(max-width:\s*960px\)[\s\S]*\.brand-svg\s*\{[\s\S]*width:\s*38px;/);
  assert.match(landingCss, /@media \(max-width:\s*560px\)[\s\S]*\.brand-svg\s*\{[\s\S]*width:\s*34px;/);

  assert.match(logoCss, /@keyframes evPhoenixReveal/);
  assert.match(logoCss, /@keyframes evPhoenixGlow/);
  assert.match(logoCss, /\[data-theme='light'\] \.ev-loader-overlay \.ev-logo-root/);
  assert.match(logoCss, /--ev-wordmark:\s*#faf7f2/);
  assert.match(logoCss, /background:\s*#030303/);
  assert.match(logoCss, /html\[data-motion='calm'\]/);
  assert.match(logoCss, /prefers-reduced-motion:\s*reduce/);

  assert.match(loaderJsx, /<AnimatedEvidenceAILogo variant="full" size="xl" cinematic/);
  assert.match(loaderJsx, /<EvidenceAIIcon size=\{120\} flying=\{false\}/);
  assert.match(loaderJsx, /ev-flight-bird-ring/);
  assert.match(loaderJsx, /ev-loader-halo-core/);
  assert.match(loaderJsx, /role="progressbar"/);
  assert.doesNotMatch(loaderJsx, /prefersCalmMotion/, 'splash 360 orbit is never silently disabled');
  assert.match(loadingCtx, /id="intro-veil"/);
  assert.match(loadingCtx, /FONT_PRELOAD_SPECS/);
  assert.match(loadingCtx, /intro/);
  assert.match(loadingCtx, /BOOT_FAILSAFE_MS/);
  assert.match(landingJsx, /landing--pending/);
  assert.match(landingJsx, /landing--revealing/);
  assert.match(landingJsx, /markMilestone\?\.\('engineReady',\s*true\)/);
  assert.match(landingJsx, /markMilestone\?\.\('particlesOrAuthReady',\s*true\)/);
  assert.match(landingJsx, /markMilestone\?\.\('interactiveReady',\s*true\)/);
  assert.match(initLandingJs, /managedVeil = false/);
  assert.match(initLandingJs, /if \(!managedVeil\)/);
  assert.match(initLandingJs, /\.sp:not\(\.hero-title\)/);
  assert.match(initLandingJs, /clearHeroTimers\(\)/);
});

test('Loading stages report honest progress below 100% until ready and compute particle convergence vectors', () => {
  assert.deepEqual(LOADER_MESSAGES, [
    'Initializing EvidenceAI...',
    'Loading application resources...',
    'Preparing document intelligence...',
    'Preparing dashboard...',
    'Almost ready...',
  ]);

  assert.ok(REVEAL_DURATION_MS >= 3000 && REVEAL_DURATION_MS <= 4000);
  assert.ok(FORMATION_STARDUST.length + EMBLEM_PARTICLES.length >= 160);

  const emptyPct = computeMilestonePercent({}, false);
  const partialPct = computeMilestonePercent({ domMounted: true, fontsReady: true }, false);
  const nearDonePct = computeMilestonePercent(
    {
      domMounted: true,
      fontsReady: true,
      engineReady: true,
      particlesOrAuthReady: true,
      interactiveReady: true,
    },
    false
  );
  const readyPct = computeMilestonePercent(
    {
      domMounted: true,
      fontsReady: true,
      engineReady: true,
      particlesOrAuthReady: true,
      interactiveReady: true,
    },
    true
  );

  assert.ok(emptyPct > 0 && emptyPct < partialPct);
  assert.ok(partialPct < nearDonePct && nearDonePct < 100, `expected honest <100% before ready, got ${nearDonePct}`);
  assert.equal(readyPct, 100);

  assert.equal(getLoadingMessage(10, false), 'Initializing EvidenceAI...');
  assert.equal(getLoadingMessage(30, false), 'Loading application resources...');
  assert.equal(getLoadingMessage(62, false), 'Preparing document intelligence...');
  assert.equal(getLoadingMessage(85, false), 'Preparing dashboard...');
  assert.equal(getLoadingMessage(100, true), 'Almost ready...');

  EMBLEM_PARTICLES.forEach((p, idx) => {
    const m = getParticleMotion(p, idx);
    assert.match(m.dx, /^-?\d+(?:\.\d+)?px$/);
    assert.match(m.dy, /^-?\d+(?:\.\d+)?px$/);
    assert.match(m.floatY, /^-?\d+(?:\.\d+)?px$/);
    assert.match(m.floatDelay, /^\d+(?:\.\d+)?s$/);
  });
});
