/* =========================================================================
   EVIDENCEAI — Interactive Experience & Client-Side RAG Preview
   Handles scroll choreography, GSAP reveals, SVG architecture diagrams,
   hero task simulator, bidirectional evidence inspector, and
   a genuine browser-side .TXT/.MD chunking + extractive retrieval engine.
   ========================================================================= */

/**
 * Wires up the homepage that Landing.jsx has just placed in `root`.
 *
 * Everything that outlives a DOM node is tracked here: window and document listeners share one
 * AbortController, timers and animation frames go through `later` and `frame`, and all GSAP work
 * happens inside a gsap.context. The returned function undoes all of it.
 */
export function initLanding({ root, particles = null, managedVeil = false }) {

  const $ = s => root.querySelector(s);
  const $$ = s => [...root.querySelectorAll(s)];
  const { gsap, ScrollTrigger } = window;

  let disposed = false;
  const ac = new AbortController();
  const on = (target, type, fn, opts = {}) => target.addEventListener(type, fn, { ...opts, signal: ac.signal });
  const timers = new Set(), frames = new Set();
  const later = (fn, ms) => {
    const id = setTimeout(() => { timers.delete(id); fn(); }, ms);
    timers.add(id);
    return id;
  };
  const frame = fn => {
    const id = requestAnimationFrame(t => { frames.delete(id); fn(t); });
    frames.add(id);
    return id;
  };
  // In a single-page app the window's load event has usually fired already
  const whenLoaded = fn => document.readyState === 'complete' ? later(fn, 0) : on(window, 'load', fn, { once: true });
  // Calm motion: settled by motionMode.js from the visitor's saved choice or the system setting.
  const RM = document.documentElement.dataset.motion === 'calm';
  // Any mouse, trackpad or pen attached counts, even if the laptop also has a touchscreen and
  // reports touch as its main input. Touch events themselves are filtered where it matters.
  const mq = s => { try { return window.matchMedia(s).matches; } catch { return false; } };
  const hasFinePointer = mq('(any-pointer: fine)') || mq('(any-hover: hover)') || !('ontouchstart' in window);
  const isTouch = e => e.pointerType === 'touch';

  // ---- Helpers ----
  const escHtml = str =>
    String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');

  let toastTimer = null;
  function showToast(msg) {
    const t = $('#toast');
    if (!t) return;
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = later(() => t.classList.remove('show'), 3400);
  }

  // ---- 0. Intro Veil ----
  const veil = $('#intro-veil');
  function dismissVeil() {
    if (veil && !veil.classList.contains('done')) {
      veil.classList.add('done');
    }
    particles?.reveal?.();
  }
  if (!managedVeil) {
    if (RM || !veil) dismissVeil();
    else {
      whenLoaded(() => later(dismissVeil, 240));
      later(dismissVeil, 1100);
    }
  }

  // ---- 1. Navbar & Mobile Menu ----
  const navbar = $('#navbar');
  const navLinks = $('#nav-links');
  const burger = $('#burger');

  function updateNavScroll() {
    if (navbar) navbar.classList.toggle('scrolled', window.scrollY > 36);
  }
  on(window, 'scroll', updateNavScroll, { passive: true });
  updateNavScroll();

  if (burger && navLinks) {
    burger.addEventListener('click', () => {
      const open = navLinks.classList.toggle('open');
      burger.setAttribute('aria-expanded', String(open));
      burger.textContent = open ? 'Close' : 'Menu';
    });
    $$('#nav-links a').forEach(a =>
      a.addEventListener('click', () => {
        navLinks.classList.remove('open');
        burger.setAttribute('aria-expanded', 'false');
        burger.textContent = 'Menu';
      })
    );
  }

  // ---- 2. Cursor Spotlight & Magnetic Buttons ----
  const spotlight = $('#cursor-spotlight');
  if (hasFinePointer && spotlight) {
    // Spotlight trails the cursor; the loop sleeps once it has caught up.
    let sx = 0, sy = 0, cx = null, cy = 0, spotRaf = null;
    const glide = () => {
      cx += (sx - cx) * 0.14;
      cy += (sy - cy) * 0.14;
      spotlight.style.transform = `translate3d(${cx.toFixed(1)}px, ${cy.toFixed(1)}px, 0)`;
      spotRaf = Math.abs(sx - cx) + Math.abs(sy - cy) > 0.4 ? frame(glide) : null;
    };
    on(window, 'pointermove', e => {
      if (isTouch(e)) return;
      sx = e.clientX;
      sy = e.clientY;
      if (cx === null) { cx = sx; cy = sy; }
      spotlight.style.opacity = '1';
      if (!spotRaf) spotRaf = frame(glide);
    }, { passive: true });
    on(document.documentElement, 'pointerleave', () => {
      spotlight.style.opacity = '0';
    });

    // Calm motion keeps every light and colour response, and skips the ones that move things
    if (!RM) $$('.magnetic').forEach(el => {
      // Measured on enter, so the button's own movement never feeds back into the pull
      let box = null;
      el.addEventListener('pointerenter', () => { box = el.getBoundingClientRect(); });
      el.addEventListener('pointermove', e => {
        if (isTouch(e)) return;
        if (!box) box = el.getBoundingClientRect();
        el.style.setProperty('--mag-x', `${((e.clientX - (box.left + box.width / 2)) * 0.18).toFixed(1)}px`);
        el.style.setProperty('--mag-y', `${((e.clientY - (box.top + box.height / 2)) * 0.26).toFixed(1)}px`);
      });
      el.addEventListener('pointerleave', () => {
        box = null;
        el.style.setProperty('--mag-x', '0px');
        el.style.setProperty('--mag-y', '0px');
      });
    });

    // Perspective tilt + cursor-tracked border glow on the secondary panels
    $$('.ev-card, .arch-detail, .route-summary').forEach(el => {
      el.classList.add('tilt');
      let raf = null;
      el.addEventListener('pointermove', e => {
        if (raf) cancelAnimationFrame(raf);
        raf = frame(() => {
          const r = el.getBoundingClientRect();
          const nx = (e.clientX - r.left) / r.width, ny = (e.clientY - r.top) / r.height;
          if (!RM) {
            el.style.setProperty('--rx', `${((0.5 - ny) * 3.2).toFixed(2)}deg`);
            el.style.setProperty('--ry', `${((nx - 0.5) * 4.2).toFixed(2)}deg`);
          }
          el.style.setProperty('--mx', `${(nx * 100).toFixed(1)}%`);
          el.style.setProperty('--my', `${(ny * 100).toFixed(1)}%`);
        });
      });
      el.addEventListener('pointerleave', () => {
        if (raf) cancelAnimationFrame(raf);
        el.style.setProperty('--rx', '0deg');
        el.style.setProperty('--ry', '0deg');
      });
    });
  }

  // ---- 3. Section Rail, Counter & WebGL Formation Switching ----
  const sections = $$('main > section');
  const rail = $('#rail');
  const counter = $('#section-counter');
  const navMap = {
    platform: 'platform',
    architecture: 'architecture',
    routing: 'architecture',
    evidence: 'evidence',
    workspace: 'workspace',
    trust: 'workspace'
  };

  sections.forEach((sec, i) => {
    if (!rail) return;
    const b = document.createElement('button');
    b.type = 'button';
    b.setAttribute('aria-label', sec.dataset.name || `Section ${i + 1}`);
    b.dataset.label = sec.dataset.name || '';
    b.addEventListener('click', () => sec.scrollIntoView({ behavior: RM ? 'auto' : 'smooth' }));
    rail.appendChild(b);
  });

  let activeSection = -1;
  function setActiveSection(idx) {
    const sec = sections[idx];
    if (!sec) return;
    if (idx === activeSection) return;
    activeSection = idx;
    document.body.classList.toggle('in-evidence', sec.id === 'evidence');
    $$('#rail button').forEach((b, j) => b.classList.toggle('on', j === idx));

    if (counter) {
      const num = String(idx + 1).padStart(2, '0');
      const tot = String(sections.length).padStart(2, '0');
      counter.textContent = `${num} / ${tot} — ${sec.dataset.name || ''}`;
      counter.classList.toggle('on-light', sec.classList.contains('light'));
    }

    const activeNav = navMap[sec.id] || '';
    $$('#nav-links a').forEach(a => a.classList.toggle('on', a.dataset.nav === activeNav));
  }

  /* Scroll → particle flow.
     Each boundary between two sections contributes 0..1 as it travels from 80% to 20% of the
     viewport height. Their sum is a continuous position on the formation track: 0 = hero,
     1 = problem … 8 = final CTA. It depends only on scroll position, so it runs backwards
     exactly as it runs forwards, and sections of any height simply dwell longer. */
  const footer = $('footer');
  let secSyncRaf = null;
  function syncScroll() {
    secSyncRaf = null;
    const vh = window.innerHeight;
    let flow = 0, active = 0;
    for (let i = 1; i < sections.length; i++) {
      const top = sections[i].getBoundingClientRect().top;
      flow += Math.max(0, Math.min(1, (vh * 0.8 - top) / (vh * 0.6)));
      if (top <= vh * 0.5) active = i;
    }
    particles?.setProgress(flow);
    setActiveSection(active);
    if (counter && footer) counter.classList.toggle('away', footer.getBoundingClientRect().top < vh - 10);
  }
  const queueSync = () => { if (!secSyncRaf) secSyncRaf = frame(syncScroll); };
  on(window, 'scroll', queueSync, { passive: true });
  on(window, 'resize', queueSync, { passive: true });
  whenLoaded(queueSync);
  syncScroll();

  // ---- 4. Hero Task Card Walkthrough (BinaryAI-exact 6-step spacious 8-state lifecycle) ----
  const HERO_QUERY = 'Analyse the uploaded policy and identify eligibility requirements, exceptions and supporting evidence.';
  const HERO_STEPS = [
    'Planning document analysis...',
    'Reading relevant document sections...',
    'Retrieving supporting evidence...',
    'Reranking relevant passages...',
    'Verifying source citations...',
    'Preparing grounded response...'
  ];
  const HERO_CITES = [
    {
      file: 'Employee_Policy.pdf · Page 4 · §2.1',
      quote: '“Employees who have completed six months of continuous full-time service qualify for core benefits.”'
    },
    {
      file: 'Employee_Policy.pdf · Page 5 · §2.4',
      quote: '“Mandatory onboarding must be finished and recorded by HR before benefit coverage is activated.”'
    },
    {
      file: 'Contractor_Terms.txt · Page 1 · Benefits_Handbook.docx · Page 31',
      quote: '“Contractors are excluded unless an exception receives prior written approval from HR.”'
    }
  ];

  const heroStepsEl = $('#hero-steps');
  if (heroStepsEl) {
    heroStepsEl.innerHTML = HERO_STEPS.map(
      txt => `<li><span class="chk" aria-hidden="true">✓</span><span>${escHtml(txt)}</span></li>`
    ).join('');
  }

  let heroTimers = [];
  let heroCountRaf = [];
  let heroHovering = false;
  let heroCiteLocked = false;
  let heroResetTimer = null;

  function scheduleHeroLoopReset(delayMs = 6200) {
    clearTimeout(heroResetTimer);
    if (RM) return;
    heroResetTimer = later(() => {
      // Never interrupt a user actively hovering or reading a selected citation
      if (heroHovering || heroCiteLocked || document.hidden || activeSection !== 0) {
        scheduleHeroLoopReset(2200);
        return;
      }
      const cardBody = $('#hero-task-card .tc-body');
      if (cardBody) cardBody.classList.add('is-resetting');
      heroTimers.push(later(() => {
        if (cardBody) cardBody.classList.remove('is-resetting');
        if (managedVeil && !RM) {
    setHeroStatus('ready', 'Ready');
    on(root, 'landing:reveal', () => later(() => runHeroDemo(false), 320), { once: true });
  } else {
    runHeroDemo(false);
  }
      }, 420));
    }, delayMs);
  }

  function animateCounter(el, target, duration) {
    if (!el) return;
    const pad = n => String(n).padStart(2, '0');
    if (RM || duration <= 0) {
      el.textContent = pad(target);
      return;
    }
    let start = null;
    function tick(now) {
      if (start === null) start = now;
      const p = Math.max(0, Math.min(1, (now - start) / duration));
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = pad(Math.round(target * eased));
      if (p < 1) heroCountRaf.push(frame(tick));
    }
    heroCountRaf.push(frame(tick));
  }

  function setHeroStatus(state, label) {
    const status = $('#hero-status');
    if (!status) return;
    status.classList.remove('ready', 'done');
    if (state === 'ready') status.classList.add('ready');
    if (state === 'done') status.classList.add('done');
    const span = status.querySelector('span');
    if (span) span.textContent = label;
  }

  function setHeroProgress(pct) {
    const pbar = $('#hero-pbar');
    const wrap = $('#hero-pbar-wrap');
    if (pbar) pbar.style.width = `${pct}%`;
    if (wrap) wrap.setAttribute('aria-valuenow', String(Math.round(pct)));
  }

  function clearHeroTimers() {
    heroTimers.forEach(clearTimeout);
    heroTimers = [];
    heroCountRaf.forEach(cancelAnimationFrame);
    heroCountRaf = [];
    clearTimeout(heroResetTimer);
  }

  function runHeroDemo(manual = false) {
    clearHeroTimers();
    if (manual) {
      heroCiteLocked = false;
      $$('[data-hero-cite]').forEach(b => b.classList.remove('sel'));
      const fEl = $('#hero-src-file');
      const qtEl = $('#hero-src-quote');
      if (fEl) fEl.textContent = 'evidence_analysis_summary';
      if (qtEl) qtEl.textContent = 'Click [1], [2], or [3] to inspect the supporting policy passage.';
    }
    const items = $$('#hero-steps li');
    const metrics = $('#hero-metrics');
    const ans = $('#hero-answer');
    const qEl = $('#hero-query-text');
    const caret = $('#hero-caret');
    const hmDocs = $('#hm-docs');
    const hmPass = $('#hm-passages');
    const hmCite = $('#hm-cites');

    items.forEach(li => li.classList.remove('on', 'is-active'));
    if (metrics) metrics.classList.remove('show');
    if (ans) ans.classList.remove('show');
    if (hmDocs) hmDocs.textContent = '00';
    if (hmPass) hmPass.textContent = '00';
    if (hmCite) hmCite.textContent = '00';
    const pbarEl = $('#hero-pbar');
    if (pbarEl) {
      pbarEl.style.transition = 'none';
      setHeroProgress(0);
      void pbarEl.offsetWidth;
      pbarEl.style.transition = '';
    } else {
      setHeroProgress(0);
    }

    // STATE 1: Ready — Typewriter query with blinking orange caret
    setHeroStatus('ready', 'Ready');
    if (qEl) qEl.textContent = '';
    if (caret) caret.classList.remove('hidden');

    const typeDelay = 16;
    for (let i = 1; i <= HERO_QUERY.length; i++) {
      heroTimers.push(later(() => {
        if (qEl) qEl.textContent = HERO_QUERY.slice(0, i);
      }, 260 + i * typeDelay));
    }

    // STATE 2: Planning begins
    const planStart = 260 + HERO_QUERY.length * typeDelay + 240;
    heroTimers.push(later(() => {
      if (caret) caret.classList.add('hidden');
      setHeroStatus('processing', 'Planning');
    }, planStart));

    // STATE 3 & 4: Progressive 6 execution steps + synchronized orange progress line
    const procStart = planStart + 480;
    heroTimers.push(later(() => {
      setHeroStatus('processing', 'Processing');
    }, procStart));

    const stepMs = 540;
    items.forEach((li, i) => {
      const tStart = i === 0 ? planStart + 120 : procStart + (i - 1) * stepMs;
      heroTimers.push(later(() => {
        li.classList.add('is-active');
        setHeroProgress(((i + 0.45) / items.length) * 100);
      }, tStart));
      heroTimers.push(later(() => {
        li.classList.remove('is-active');
        li.classList.add('on');
        setHeroProgress(((i + 1) / items.length) * 100);
      }, tStart + Math.floor(stepMs * 0.78)));
    });

    // STATE 5: Metrics count-up reveal
    const finishT = procStart + (items.length - 1) * stepMs + 220;
    heroTimers.push(later(() => {
      if (metrics) metrics.classList.add('show');
      animateCounter(hmDocs, 3, 450);
      animateCounter(hmPass, 14, 650);
      animateCounter(hmCite, 3, 500);
    }, finishT));

    // STATE 6 & 7: Output preview + Completed status
    heroTimers.push(later(() => {
      if (ans) ans.classList.add('show');
      setHeroStatus('done', 'Completed');
      // STATE 8: Calm hold, then smooth reset loop (pauses on hover / citation click)
      scheduleHeroLoopReset(6200);
    }, finishT + 260));
  }

  if (managedVeil && !RM) {
    setHeroStatus('ready', 'Ready');
    on(root, 'landing:reveal', () => later(() => runHeroDemo(false), 320), { once: true });
  } else {
    runHeroDemo(false);
  }
  const replayBtn = $('#hero-replay');
  if (replayBtn) replayBtn.addEventListener('click', () => runHeroDemo(true));

  $$('[data-hero-cite]').forEach(btn => {
    btn.addEventListener('click', () => {
      heroCiteLocked = true;
      const idx = Number(btn.dataset.heroCite);
      $$('[data-hero-cite]').forEach(b => b.classList.toggle('sel', b === btn));
      const c = HERO_CITES[idx];
      if (!c) return;
      $('#hero-src-file').textContent = c.file;
      $('#hero-src-quote').textContent = c.quote;
    });
  });

  // Subtle 3D perspective tilt + cursor spotlight glow on Hero Task Panel
  const heroCard = $('#hero-task-card');
  if (heroCard) {
    heroCard.addEventListener('pointerenter', () => { heroHovering = true; });
    heroCard.addEventListener('pointerleave', () => { heroHovering = false; });
  }
  if (heroCard && hasFinePointer) {
    let tcRaf = null;
    heroCard.addEventListener('pointermove', e => {
      if (tcRaf) cancelAnimationFrame(tcRaf);
      tcRaf = frame(() => {
        const r = heroCard.getBoundingClientRect();
        const nx = (e.clientX - r.left) / r.width;
        const ny = (e.clientY - r.top) / r.height;
        const ry = (nx - 0.5) * 6.5;
        const rx = (0.5 - ny) * 5.0;
        if (!RM) {
          heroCard.style.setProperty('--tc-rx', `${rx.toFixed(2)}deg`);
          heroCard.style.setProperty('--tc-ry', `${ry.toFixed(2)}deg`);
          heroCard.style.setProperty('--tc-ty', '-4px');
        }
        heroCard.style.setProperty('--tc-mx', `${(nx * 100).toFixed(1)}%`);
        heroCard.style.setProperty('--tc-my', `${(ny * 100).toFixed(1)}%`);
      });
    });
    heroCard.addEventListener('pointerleave', () => {
      if (tcRaf) cancelAnimationFrame(tcRaf);
      heroCard.style.setProperty('--tc-rx', '0deg');
      heroCard.style.setProperty('--tc-ry', '0deg');
      heroCard.style.setProperty('--tc-ty', '0px');
    });
  }

  // ---- 5. Platform Understanding Interactive Stages ----
  const stageCards = $$('#platform-stages .stage-card');
  stageCards.forEach(card => {
    const activate = () => {
      stageCards.forEach(c => c.classList.toggle('active', c === card));
    };
    card.addEventListener('click', activate);
    card.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        activate();
      }
    });
  });

  // ---- 6. Adaptive RAG Architecture (8-Stage SVG + Timeline) ----
  const ARCH_STAGES = [
    {
      shortTitle: 'Ingestion',
      title: 'Document Ingestion',
      short: 'Files enter the library with validation and metadata.',
      desc: 'Accepts structured and unstructured files with real type and size checks, assigning document identifiers before parsing begins.',
      inp: 'PDF, DOCX, TXT, MD',
      out: 'Validated Document Record'
    },
    {
      shortTitle: 'Extraction',
      title: 'Text Extraction',
      short: 'Reading order, headings and pages preserved.',
      desc: 'Extracts clean text while keeping section boundaries, tables, and page numbers attached so citations always resolve precisely.',
      inp: 'Raw Document File',
      out: 'Page-Aware Text Stream'
    },
    {
      shortTitle: 'Chunking',
      title: 'Intelligent Chunking',
      short: 'Overlapping passages keep qualifiers intact.',
      desc: 'Splits extracted pages into semantically coherent passages with overlap so definitions, conditions, and exceptions stay together.',
      inp: 'Page-Aware Text',
      out: 'Indexed Chunk Windows'
    },
    {
      shortTitle: 'Embeddings',
      title: 'Embedding Generation',
      short: 'Passages encoded by semantic meaning.',
      desc: 'Maps every chunk into dense vector representations (via backend embedding models) alongside lexical tokens for exact term matching.',
      inp: 'Chunk Windows',
      out: 'Vector + Token Index'
    },
    {
      shortTitle: 'Retrieval',
      title: 'Vector Retrieval',
      short: 'Adaptive route gathers candidate passages.',
      desc: 'Executes the selected search strategy — single semantic pass, hybrid sparse/dense search, or multi-document fan-out — to pull top candidates.',
      inp: 'Routed Query Vector',
      out: 'Candidate Passages'
    },
    {
      shortTitle: 'Ranking',
      title: 'Contextual Ranking',
      short: 'Cross-encoder style reranking sharpens focus.',
      desc: 'Re-scores candidate chunks against the exact question nuance, pushing genuinely supporting clauses to the front of the reasoning window.',
      inp: 'Candidate Passages',
      out: 'Top Ranked Evidence'
    },
    {
      shortTitle: 'Reasoning',
      title: 'LLM Reasoning',
      short: 'Constrained synthesis grounded in context.',
      desc: 'Synthesizes a concise answer strictly from ranked evidence passages, preserving nuance, exceptions, and explicit gaps in the corpus.',
      inp: 'Ranked Evidence Set',
      out: 'Draft Cited Answer'
    },
    {
      shortTitle: 'Response',
      title: 'Evidence-Grounded Response',
      short: 'Every claim linked to traceable provenance.',
      desc: 'Verifies each generated claim against its retrieved source passage, attaches clickable citation markers, and flags anything unsupported.',
      inp: 'Draft Cited Answer',
      out: 'Verified Answer + Trail'
    }
  ];

  const pipeRail = $('#pipeline-rail');
  if (pipeRail) {
    pipeRail.insertAdjacentHTML(
      'beforeend',
      ARCH_STAGES.map(
        (s, i) => `
          <button class="pipe-step" type="button" data-pipe="${i}">
            <span class="p-dot" aria-hidden="true"></span>
            <span class="p-num">Step ${i + 1}</span>
            <h4>${escHtml(s.shortTitle)}</h4>
            <p>${escHtml(s.short)}</p>
          </button>`
      ).join('')
    );
  }

  function selectArchStage(idx) {
    const s = ARCH_STAGES[idx];
    if (!s) return;
    $('#arch-stage-label').textContent = `Stage ${String(idx + 1).padStart(2, '0')} / 08`;
    $('#arch-stage-title').textContent = s.title;
    $('#arch-stage-desc').textContent = s.desc;
    $('#arch-stage-in').textContent = s.inp;
    $('#arch-stage-out').textContent = s.out;

    $$('[data-arch]').forEach(n => n.classList.toggle('active', Number(n.dataset.arch) === idx));
    $$('[data-pipe]').forEach(p => p.classList.toggle('selected', Number(p.dataset.pipe) === idx));
    $$('#arch-svg .svg-link').forEach(link => {
      const pair = (link.dataset.link || '').split(',').map(Number);
      link.classList.toggle('active', pair[1] <= idx || pair.includes(idx));
    });
    $$('#arch-svg .flow-pulse').forEach(pulse => {
      const pair = (pulse.dataset.pulseLink || '').split(',').map(Number);
      pulse.classList.toggle('is-active', pair[1] <= idx || pair.includes(idx));
    });
  }

  $$('[data-arch]').forEach(node => {
    const idx = Number(node.dataset.arch);
    const handler = () => selectArchStage(idx);
    node.addEventListener('click', handler);
    node.addEventListener('pointerenter', () => {
      $$('#arch-svg .svg-link').forEach(link => {
        const pair = (link.dataset.link || '').split(',').map(Number);
        if (pair.includes(idx)) link.classList.add('hover-lit');
      });
      $$('#arch-svg .flow-pulse').forEach(pulse => {
        const pair = (pulse.dataset.pulseLink || '').split(',').map(Number);
        if (pair.includes(idx)) pulse.classList.add('hover-lit');
      });
    });
    node.addEventListener('pointerleave', () => {
      $$('#arch-svg .hover-lit').forEach(el => el.classList.remove('hover-lit'));
    });
    node.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        handler();
      }
    });
  });
  $$('[data-pipe]').forEach(btn => {
    btn.addEventListener('click', () => selectArchStage(Number(btn.dataset.pipe)));
  });
  selectArchStage(0);

  // ---- 7. Adaptive Retrieval Routing Simulator ----
  const ROUTES = [
    {
      label: 'Simple Lookup',
      routeIdx: 0,
      mode: 'Pathway · Simple Single Pass',
      desc: 'Fast, targeted lookup when a straightforward fact lives inside one section of a single uploaded document.',
      steps: ['Query', 'Semantic Lookup', 'Top Passage', 'Cited Answer']
    },
    {
      label: 'Hybrid Synthesis',
      routeIdx: 1,
      mode: 'Pathway · Hybrid Vector + Rerank',
      desc: 'Combines dense semantic similarity with exact keyword matching and reranking for nuanced policy or technical questions.',
      steps: ['Query', 'Decomposition', 'Vector + Lexical', 'Reranker', 'Grounded Answer']
    },
    {
      label: 'Multi-Doc Compare',
      routeIdx: 2,
      mode: 'Pathway · Multi-Document Comparison',
      desc: 'Fans out across multiple documents simultaneously to reconcile overlapping rules, exceptions, or version changes side by side.',
      steps: ['Query', 'Doc Fan-Out', 'Cross-Doc Align', 'Conflict Check', 'Structured Answer']
    },
    {
      label: 'Claim Verification',
      routeIdx: 3,
      mode: 'Pathway · Claim Audit & Verification',
      desc: 'Extracts individual assertions from a draft response and explicitly marks each statement as supported or lacking source evidence.',
      steps: ['Draft Claims', 'Evidence Lookup', 'Span Match', 'Flag Unverified']
    }
  ];

  const routeTabsEl = $('#route-tabs');
  let routeTimers = [];

  function activateRoute(idx) {
    const r = ROUTES[idx];
    if (!r) return;
    routeTimers.forEach(clearTimeout);
    routeTimers = [];

    $$('.route-tab').forEach((t, i) => t.setAttribute('aria-selected', String(i === idx)));
    $('#route-mode-label').textContent = r.mode;
    $('#route-desc').textContent = r.desc;

    // Highlight active SVG path + node
    ROUTES.forEach((_, j) => {
      const link = $(`#rl-${j}`);
      const node = $(`#rn-${j}`);
      if (link) link.classList.toggle('active', j === r.routeIdx);
      if (node) node.classList.toggle('active', j === r.routeIdx);
    });

    const stepsEl = $('#route-steps');
    if (stepsEl) {
      stepsEl.innerHTML = r.steps
        .map((st, i) => `<span class="route-pill">${escHtml(st)}</span>${i < r.steps.length - 1 ? '<span style="color:var(--mu-dim);font-size:11px">→</span>' : ''}`)
        .join('');
      const pills = $$('#route-steps .route-pill');
      pills.forEach((pill, i) => {
        if (RM) pill.classList.add('on');
        else routeTimers.push(later(() => pill.classList.add('on'), 90 + i * 220));
      });
    }
  }

  if (routeTabsEl) {
    ROUTES.forEach((r, i) => {
      const b = document.createElement('button');
      b.className = 'route-tab';
      b.type = 'button';
      b.role = 'tab';
      b.textContent = r.label;
      b.setAttribute('aria-selected', String(i === 0));
      b.addEventListener('click', () => activateRoute(i));
      routeTabsEl.appendChild(b);
    });
  }
  $$('[data-route-idx]').forEach(node => {
    const go = () => activateRoute(Number(node.dataset.routeIdx));
    node.addEventListener('click', go);
    node.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        go();
      }
    });
  });
  activateRoute(0);

  // ---- 8. Evidence-Aware Intelligence Bidirectional Inspector ----
  const EV_DEMO = [
    {
      file: 'Employee_Policy.pdf',
      page: 'Page 4 · §2.1',
      before: 'Employees who have completed ',
      mark: 'six months of continuous full-time service',
      after: ' qualify for core company benefit plans.',
      match: 92,
      status: 'Supported (demo passage)',
      ok: true
    },
    {
      file: 'Employee_Policy.pdf',
      page: 'Page 5 · §2.4',
      before: 'Coverage activates automatically once ',
      mark: 'mandatory onboarding is finished',
      after: ' and verified in the HR portal.',
      match: 88,
      status: 'Supported (demo passage)',
      ok: true
    },
    {
      file: 'Contractor_Terms.txt',
      page: 'Page 1 · §1.3',
      before: 'Independent contractors and temporary workers ',
      mark: 'are excluded from employee benefit programmes',
      after: ' under standard engagement agreements.',
      match: 91,
      status: 'Supported (demo passage)',
      ok: true
    },
    {
      file: 'Benefits_Handbook.docx',
      page: 'Page 31 · §9.2',
      before: 'Any policy exception ',
      mark: 'requires prior written approval from HR',
      after: ' prior to plan enrolment.',
      match: 83,
      status: 'Supported (demo passage)',
      ok: true
    },
    {
      file: 'No matching source document',
      page: '—',
      before: 'No passage in the sample corpus mentions ',
      mark: 'automatic annual renewal of travel stipends',
      after: '. Rather than inventing a citation, EvidenceAI flags this claim for review.',
      match: 12,
      status: 'Unverified · Flagged for review',
      ok: false
    },
    {
      file: 'Benefits_Handbook.docx',
      page: 'Page 36 · §11.1',
      before: 'Reimbursements (§11.1): ',
      mark: 'Approved learning expenses up to the annual stipend cap',
      after: ' require itemized receipts submitted within thirty days.',
      match: null,
      status: 'Indexed corpus passage · not cited in demo answer',
      ok: null
    },
    {
      file: 'Contractor_Terms.txt',
      page: 'Page 3 · §4.0',
      before: 'Confidentiality (§4.0): All working documents, policies, and project artifacts shared during an engagement ',
      mark: 'remain confidential for three years after completion',
      after: '.',
      match: null,
      status: 'Indexed corpus passage · not cited in demo answer',
      ok: null
    }
  ];

  function selectEvidence(idx) {
    const e = EV_DEMO[idx];
    if (!e) return;

    $$('[data-ev]').forEach(b => b.classList.toggle('sel', Number(b.dataset.ev) === idx));
    $$('[data-ev-claim]').forEach(c => c.classList.toggle('active', Number(c.dataset.evClaim) === idx));
    $$('[data-ev-node]').forEach(n => n.classList.toggle('active', Number(n.dataset.evNode) === idx));
    particles?.setEvidenceActive?.(idx);

    const matchRow = e.match === null
      ? `<span>Source Role</span><span style="color:var(--or-amber)">Corpus ref (indexed)</span>`
      : `<span>Demo Match</span>
          <div class="match-bar">
            <div class="track"><i style="width:${e.match}%;background:${e.ok ? 'linear-gradient(90deg,var(--or),var(--or-amber))' : 'var(--warn)'}"></i></div>
            <span>${e.match}%</span>
          </div>`;

    const statusClass = e.ok === true ? 'ev-status-ok' : (e.ok === false ? 'ev-status-warn' : '');
    const statusStyle = e.ok === null ? ' style="color:var(--iv-soft)"' : '';

    const insp = $('#ev-inspector');
    if (insp) {
      insp.innerHTML = `
        <div class="ev-passage">…${escHtml(e.before)}<mark>${escHtml(e.mark)}</mark>${escHtml(e.after)}…</div>
        <div class="ev-kv"><span>Document</span><span>${escHtml(e.file)}</span></div>
        <div class="ev-kv"><span>Location</span><span>${escHtml(e.page)}</span></div>
        <div class="ev-kv">${matchRow}</div>
        <div class="ev-kv" style="border-bottom:0">
          <span>Verification</span>
          <span class="${statusClass}"${statusStyle}>${escHtml(e.status)}</span>
        </div>`;
    }
  }

  // One hover state for the particles, the SVG anchors and the numbered markers in the answer
  function hoverEvidence(idx) {
    particles?.setEvidenceHover?.(idx);
    $('#constellation-svg')?.classList.toggle('has-hover', idx >= 0);
    $$('[data-ev-node]').forEach(n => n.classList.toggle('is-hover', Number(n.dataset.evNode) === idx));
    $$('[data-ev]').forEach(b => b.classList.toggle('is-hover', Number(b.dataset.ev) === idx));
  }

  $$('[data-ev]').forEach(b => {
    const idx = Number(b.dataset.ev);
    b.addEventListener('click', () => selectEvidence(idx));
    b.addEventListener('pointerenter', () => hoverEvidence(idx));
    b.addEventListener('pointerleave', () => hoverEvidence(-1));
    b.addEventListener('focus', () => hoverEvidence(idx));
    b.addEventListener('blur', () => hoverEvidence(-1));
  });
  $$('[data-ev-node]').forEach(n => {
    const idx = Number(n.dataset.evNode);
    const fn = () => selectEvidence(idx);
    n.addEventListener('click', fn);
    n.addEventListener('pointerenter', () => hoverEvidence(idx));
    n.addEventListener('pointerleave', () => hoverEvidence(-1));
    n.addEventListener('focus', () => hoverEvidence(idx));
    n.addEventListener('blur', () => hoverEvidence(-1));
    n.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        fn();
      }
    });
  });
  selectEvidence(0);

  // ---- 9. Working Client-Side RAG Platform Preview ----
  // Preloaded sample corpus + real .TXT/.MD browser-side chunking & extractive retrieval.
  const STOPWORDS = new Set([
    'a', 'an', 'the', 'and', 'or', 'but', 'if', 'then', 'else', 'when', 'at', 'by', 'for', 'with',
    'about', 'against', 'between', 'into', 'through', 'during', 'before', 'after', 'above',
    'below', 'to', 'from', 'up', 'down', 'in', 'out', 'on', 'off', 'over', 'under', 'again',
    'further', 'once', 'here', 'there', 'where', 'why', 'how', 'all', 'any', 'both', 'each',
    'few', 'more', 'most', 'other', 'some', 'such', 'no', 'nor', 'not', 'only', 'own', 'same',
    'so', 'than', 'too', 'very', 'can', 'will', 'just', 'should', 'now', 'is', 'are', 'was',
    'were', 'be', 'been', 'being', 'have', 'has', 'had', 'do', 'does', 'did', 'what', 'which',
    'who', 'whom', 'this', 'that', 'these', 'those', 'it', 'its', 'of', 'as', 'my', 'your', 'our'
  ]);

  function tokenize(text) {
    return (text.toLowerCase().match(/[a-z0-9]{2,}/g) || []).filter(w => !STOPWORDS.has(w));
  }

  function chunkText(text, maxChars = 340, overlapChars = 60) {
    const clean = text.replace(/\r\n/g, '\n').trim();
    if (!clean) return [];
    const paras = clean.split(/\n{2,}/).map(p => p.trim()).filter(Boolean);
    const chunks = [];
    let page = 1;
    let buf = '';
    paras.forEach(p => {
      if ((buf + ' ' + p).length > maxChars && buf) {
        chunks.push({ page, text: buf.trim() });
        const tail = buf.slice(-overlapChars).trim();
        buf = (tail ? tail + ' ' : '') + p;
        if (chunks.length % 2 === 0) page++;
      } else {
        buf = buf ? buf + ' ' + p : p;
      }
    });
    if (buf.trim()) chunks.push({ page, text: buf.trim() });
    return chunks.length ? chunks : [{ page: 1, text: clean.slice(0, maxChars) }];
  }

  let docs = [
    {
      id: 'd1',
      name: 'Employee_Policy.pdf',
      type: 'demo',
      size: '412 KB',
      status: 'Demo corpus',
      chunks: [
        { page: 4, text: 'Eligibility (§2.1): Employees who have completed six months of continuous full-time service qualify for core health, dental, and wellness benefit programmes.' },
        { page: 5, text: 'Onboarding (§2.4): Mandatory security and workplace onboarding must be finished and recorded by HR before benefit coverage becomes active.' },
        { page: 7, text: 'Working Hours (§3.2): Core collaboration hours run from 10:00 to 15:00 local time. Flexible hybrid scheduling requires manager coordination.' }
      ]
    },
    {
      id: 'd2',
      name: 'Contractor_Terms.txt',
      type: 'demo',
      size: '18 KB',
      status: 'Demo corpus',
      chunks: [
        { page: 1, text: 'Benefits Exclusion (§1.3): Independent contractors, consultants, and temporary agency staff are excluded from employee benefit programmes under standard engagement agreements.' },
        { page: 2, text: 'Equipment (§2.1): Contractors use their own workstations unless an engagement schedule explicitly approves company-issued hardware.' },
        { page: 3, text: 'Confidentiality (§4.0): All working documents, policies, and project artifacts shared during an engagement remain confidential for three years after completion.' }
      ]
    },
    {
      id: 'd3',
      name: 'Benefits_Handbook.docx',
      type: 'demo',
      size: '286 KB',
      status: 'Demo corpus',
      chunks: [
        { page: 14, text: 'Annual Leave (§5.1): Eligible full-time employees accrue twenty days of paid leave per calendar year, prorated during the first six months.' },
        { page: 31, text: 'Exceptions (§9.2): Any exception to standard eligibility rules or contractor benefit exclusions requires prior written approval from HR before enrolment.' },
        { page: 36, text: 'Reimbursements (§11.1): Approved learning expenses up to the annual stipend cap require itemized receipts submitted within thirty days.' }
      ]
    }
  ];

  let activeDocId = 'd1';
  let lastRetrieved = [];
  let lastTerms = [];

  function totalIndexedChunks() {
    return docs.reduce((sum, d) => sum + (d.chunks ? d.chunks.length : 0), 0);
  }

  function renderDocList() {
    const listEl = $('#wb-doc-list');
    if (!listEl) return;
    const indexedCount = docs.filter(d => d.chunks && d.chunks.length > 0).length;
    $('#wb-doc-count').textContent = `${docs.length} ${docs.length === 1 ? 'doc' : 'docs'}`;
    $('#wb-stat-docs').textContent = String(indexedCount);
    $('#wb-stat-chunks').textContent = String(totalIndexedChunks());

    listEl.innerHTML = docs
      .map(d => {
        const tagClass =
          d.type === 'live' ? 'tag-live' :
            d.type === 'demo' ? 'tag-demo' :
              d.type === 'validated' ? 'tag-val' : 'tag-err';
        const chunkInfo = d.chunks ? `${d.chunks.length} chunks` : d.size;
        return `
          <div class="wb-doc ${d.id === activeDocId ? 'active' : ''}" data-doc-id="${escHtml(d.id)}" tabindex="0" role="button">
            <div class="wb-doc-top">
              <span class="wb-doc-name" title="${escHtml(d.name)}">${escHtml(d.name)}</span>
              ${d.type !== 'demo' ? `<button class="wb-doc-del" type="button" data-del-id="${escHtml(d.id)}" aria-label="Remove ${escHtml(d.name)}">×</button>` : ''}
            </div>
            <div class="wb-doc-meta">
              <span class="${tagClass}">${escHtml(d.status)}</span>
              <span>${escHtml(chunkInfo)}</span>
            </div>
          </div>`;
      })
      .join('');

    $$('.wb-doc').forEach(el => {
      const openDoc = e => {
        if (e && e.target.closest('.wb-doc-del')) return;
        activeDocId = el.dataset.docId;
        renderDocList();
        const doc = docs.find(d => d.id === activeDocId);
        if (doc && doc.chunks && doc.chunks.length) {
          renderEvidenceSnippets(
            doc.chunks.slice(0, 3).map(c => ({ docName: doc.name, page: c.page, text: c.text, score: null, matched: 0, queryCount: 0 })),
            [],
            `Inspecting ${doc.name}`
          );
        } else if (doc) {
          $('#wb-ev-tag').textContent = 'Validation only';
          $('#wb-snippet-list').innerHTML = `<div class="wb-snippet"><div class="wb-snippet-head"><span>${escHtml(doc.name)}</span><span>${escHtml(doc.size)}</span></div><p>${escHtml(doc.note || 'This preview reads .TXT and .MD files. Sign in to index PDF and DOCX documents.')}</p></div>`;
        }
      };
      el.addEventListener('click', openDoc);
      el.addEventListener('keydown', e => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          openDoc(null);
        }
      });
    });

    $$('[data-del-id]').forEach(btn => {
      btn.addEventListener('click', e => {
        e.stopPropagation();
        const id = btn.dataset.delId;
        docs = docs.filter(d => d.id !== id);
        if (activeDocId === id) activeDocId = docs[0] ? docs[0].id : null;
        renderDocList();
        showToast('Document removed from browser session.');
      });
    });
  }

  function highlightTerms(text, terms) {
    let safe = escHtml(text);
    if (!terms.length) return safe;
    const unique = [...new Set(terms)].sort((a, b) => b.length - a.length);
    const re = new RegExp(`\\b(${unique.map(t => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})\\w*`, 'gi');
    return safe.replace(re, m => `<mark>${m}</mark>`);
  }

  function renderEvidenceSnippets(items, terms, tagText, selectedIdx = 0) {
    const el = $('#wb-snippet-list');
    const tag = $('#wb-ev-tag');
    if (tag) tag.textContent = tagText;
    if (!el) return;

    if (!items.length) {
      el.innerHTML = `<div class="wb-snippet"><p>No matching chunks found for this query in the indexed text corpus.</p></div>`;
      return;
    }

    el.innerHTML = items
      .map((it, i) => {
        const badge =
          it.score !== null
            ? `<span>[${i + 1}] · ${it.matched}/${it.queryCount} terms · ${it.score.toFixed(2)}</span>`
            : `<span>Chunk ${i + 1} · p.${it.page}</span>`;
        return `
          <div class="wb-snippet ${i === selectedIdx ? 'sel' : ''}" data-snip-idx="${i}">
            <div class="wb-snippet-head">
              <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${escHtml(it.docName)} · p.${it.page}</span>
              ${badge}
            </div>
            <p>${highlightTerms(it.text, terms)}</p>
          </div>`;
      })
      .join('');
  }

  // Genuine BM25-inspired lexical overlap retrieval across all loaded chunks
  function retrieveChunks(query) {
    const qTerms = [...new Set(tokenize(query))];
    if (!qTerms.length) return { results: [], qTerms: [] };

    const allChunks = [];
    docs.forEach(d => {
      if (!d.chunks) return;
      d.chunks.forEach(c => {
        const toks = tokenize(c.text);
        const head = tokenize((c.text.match(/^[^:]{1,60}:/) || [''])[0]);
        allChunks.push({ docName: d.name, page: c.page, text: c.text, toks, head });
      });
    });
    if (!allChunks.length) return { results: [], qTerms };

    const df = {};
    qTerms.forEach(qt => {
      df[qt] = allChunks.filter(c => c.toks.some(t => t.startsWith(qt) || qt.startsWith(t))).length;
    });

    const N = allChunks.length;
    const avgLen = allChunks.reduce((s, c) => s + c.toks.length, 0) / N || 1;
    const k1 = 1.2, b = 0.75;

    const scored = allChunks
      .map(c => {
        let score = 0;
        let matched = 0;
        qTerms.forEach(qt => {
          // A loose stem hit ("require" for "requirements") counts for less than the term itself,
          // and a hit in the passage heading ("Eligibility (§2.1): …") counts for more.
          const tf = c.toks.reduce((n, t) => n + (t.startsWith(qt) ? 1 : qt.startsWith(t) ? 0.4 : 0), 0)
            + (c.head.some(t => t.startsWith(qt)) ? 1 : 0);
          if (tf > 0) {
            matched++;
            const idf = Math.log(1 + (N - df[qt] + 0.5) / (df[qt] + 0.5));
            score += idf * ((tf * (k1 + 1)) / (tf + k1 * (1 - b + b * (c.toks.length / avgLen))));
          }
        });
        return {
          docName: c.docName,
          page: c.page,
          text: c.text,
          score,
          matched,
          queryCount: qTerms.length
        };
      })
      .filter(r => r.score > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 3);

    return { results: scored, qTerms };
  }

  function appendChatMessage(role, html) {
    const log = $('#wb-chat-log');
    if (!log) return;
    const div = document.createElement('div');
    div.className = `msg ${role}`;
    div.innerHTML = html;
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
    return div;
  }

  function handleQuery(rawQuery) {
    const q = rawQuery.trim();
    if (!q) return;

    appendChatMessage('user', escHtml(q));
    const { results, qTerms } = retrieveChunks(q);
    lastRetrieved = results;
    lastTerms = qTerms;

    if (!results.length) {
      appendChatMessage(
        'ai',
        `<div class="msg-label">● Extractive Retrieval · No Match</div>
         <p>No supporting passages matched <strong>${escHtml(qTerms.join(', ') || q)}</strong> in the currently indexed text documents. Rather than fabricating an answer, EvidenceAI reports zero grounded matches.</p>
         <p class="msg-note">Tip: upload a <code>.txt</code> or <code>.md</code> document to index it live, or ask about eligibility, onboarding, contractors, leave, or exceptions.</p>`
      );
      renderEvidenceSnippets([], [], '0 matches');
      return;
    }

    const answerLines = results
      .map((r, i) => {
        // Take first concise sentence containing highest match relevance
        const sentences = r.text.split(/(?<=[.!?])\s+/);
        const best =
          sentences.find(s => qTerms.some(t => s.toLowerCase().includes(t))) || sentences[0];
        return `${escHtml(best)}<button class="cite-btn wb-cite" type="button" data-wb-cite="${i}">${i + 1}</button>`;
      })
      .join(' ');

    const msgEl = appendChatMessage(
      'ai',
      `<div class="msg-label">● Local Extractive Answer · ${results.length} Source${results.length > 1 ? 's' : ''} Retrieved</div>
       <p>${answerLines}</p>
       <p class="msg-note">Lexical BM25 retrieval across ${totalIndexedChunks()} indexed chunks (terms: ${escHtml(qTerms.join(', '))}). Sign in for AI-written answers across your own files.</p>`
    );

    msgEl.querySelectorAll('.wb-cite').forEach(btn => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.wbCite);
        msgEl.querySelectorAll('.wb-cite').forEach(b => b.classList.toggle('sel', b === btn));
        renderEvidenceSnippets(lastRetrieved, lastTerms, `${lastRetrieved.length} retrieved`, idx);
      });
    });

    renderEvidenceSnippets(results, qTerms, `${results.length} retrieved`, 0);
  }

  // Handle file upload / validation (real browser-side reading for .txt / .md)
  const ALLOWED_EXT = new Set(['pdf', 'docx', 'txt', 'md']);
  const MAX_BYTES = 25 * 1024 * 1024;

  async function processFiles(fileList) {
    const files = [...fileList];
    for (const f of files) {
      const ext = (f.name.split('.').pop() || '').toLowerCase();
      const sizeStr = f.size < 1024 ? `${f.size} B` : f.size < 1048576 ? `${(f.size / 1024).toFixed(0)} KB` : `${(f.size / 1048576).toFixed(1)} MB`;
      const id = 'u_' + Math.random().toString(36).slice(2, 9);

      if (!ALLOWED_EXT.has(ext)) {
        docs.unshift({
          id, name: f.name, type: 'error', size: sizeStr, status: 'Unsupported type',
          note: `Only PDF, DOCX, TXT, and MD files are accepted. "${f.name}" was rejected.`
        });
        showToast(`Rejected ${f.name}: use PDF, DOCX, TXT, or MD.`);
        continue;
      }

      if (f.size > MAX_BYTES) {
        docs.unshift({
          id, name: f.name, type: 'error', size: sizeStr, status: 'Exceeds 25 MB',
          note: `"${f.name}" (${sizeStr}) exceeds the 25 MB browser validation limit.`
        });
        showToast(`Rejected ${f.name}: file exceeds 25 MB limit.`);
        continue;
      }

      if (ext === 'txt' || ext === 'md') {
        try {
          const text = await f.text();
          const chunks = chunkText(text);
          if (!chunks.length) {
            docs.unshift({ id, name: f.name, type: 'error', size: sizeStr, status: 'Empty file' });
          } else {
            docs.unshift({ id, name: f.name, type: 'live', size: sizeStr, status: 'Indexed live', chunks });
            activeDocId = id;
            showToast(`Indexed ${f.name} into ${chunks.length} searchable chunks.`);
          }
        } catch {
          docs.unshift({ id, name: f.name, type: 'error', size: sizeStr, status: 'Read failed' });
        }
      } else {
        docs.unshift({
          id, name: f.name, type: 'validated', size: sizeStr, status: 'Validated · sign in to index',
          note: `${f.name} passed type & size validation (${sizeStr}). Sign in to index PDF and DOCX documents in your workspace.`
        });
        activeDocId = id;
        showToast(`Validated ${f.name} (sign in to index ${ext.toUpperCase()} files).`);
      }
    }
    renderDocList();
    const cur = docs.find(d => d.id === activeDocId);
    if (cur && cur.chunks) {
      renderEvidenceSnippets(
        cur.chunks.slice(0, 3).map(c => ({ docName: cur.name, page: c.page, text: c.text, score: null })),
        [],
        `Inspecting ${cur.name}`
      );
    }
  }

  const wbDrop = $('#wb-drop');
  const wbFile = $('#wb-file-input');
  if (wbDrop && wbFile) {
    wbDrop.addEventListener('click', () => wbFile.click());
    wbDrop.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        wbFile.click();
      }
    });
    wbFile.addEventListener('change', () => {
      processFiles(wbFile.files);
      wbFile.value = '';
    });
    ['dragover', 'dragenter'].forEach(ev =>
      wbDrop.addEventListener(ev, e => {
        e.preventDefault();
        wbDrop.classList.add('hov');
      })
    );
    ['dragleave', 'drop'].forEach(ev =>
      wbDrop.addEventListener(ev, e => {
        e.preventDefault();
        wbDrop.classList.remove('hov');
      })
    );
    wbDrop.addEventListener('drop', e => {
      if (e.dataTransfer && e.dataTransfer.files) processFiles(e.dataTransfer.files);
    });
  }

  const wbForm = $('#wb-form');
  const wbInput = $('#wb-input');
  if (wbForm && wbInput) {
    wbForm.addEventListener('submit', e => {
      e.preventDefault();
      handleQuery(wbInput.value);
      wbInput.value = '';
    });
  }
  $$('.wb-prompt-btn').forEach(btn => {
    btn.addEventListener('click', () => handleQuery(btn.dataset.q || ''));
  });

  // Seed initial workspace state
  renderDocList();
  appendChatMessage(
    'ai',
    `<div class="msg-label">● Ready · 3 Demo Documents Loaded</div>
     <p>Ask a question below — or drop your own <strong>.txt / .md</strong> file on the left to chunk, index, and retrieve real passages directly in your browser.</p>`
  );
  handleQuery('What are the eligibility requirements?');

  // ---- 11. GSAP Scroll Choreography (graceful fallback if offline) ----
  function splitWords(el) {
    const out = [];
    const walk = (node, inEm) => {
      [...node.childNodes].forEach(c => {
        if (c.nodeType === 3) {
          c.textContent.split(/(\s+)/).forEach(part => {
            if (!part) return;
            if (/^\s+$/.test(part)) {
              node.insertBefore(document.createTextNode(' '), c);
              return;
            }
            const w = document.createElement('span');
            w.className = 'w';
            const inner = document.createElement('span');
            inner.textContent = part;
            if (inEm) {
              const em = document.createElement('em');
              em.appendChild(inner);
              w.appendChild(em);
            } else {
              w.appendChild(inner);
            }
            node.insertBefore(w, c);
            out.push(inner);
          });
          node.removeChild(c);
        } else if (c.nodeType === 1 && c.tagName === 'EM') {
          const tmp = document.createElement('span');
          tmp.textContent = c.textContent;
          node.insertBefore(tmp, c);
          node.removeChild(c);
          walk(tmp, true);
          while (tmp.firstChild) node.insertBefore(tmp.firstChild, tmp);
          node.removeChild(tmp);
        }
      });
    };
    walk(el, false);
    return out;
  }

  function initChoreography() {
    const hasGSAP = !!(gsap && ScrollTrigger);
    const pipeSteps = $$('#pipeline-rail .pipe-step');
    const pipeBar = $('#pipeline-bar');

    if (!hasGSAP) {
      pipeSteps.forEach(s => s.classList.add('on'));
      if (pipeBar) pipeBar.style.transform = 'scaleX(1)';
      return;
    }

    gsap.registerPlugin(ScrollTrigger);
    // Positions depend on final text size; measure again once the local fonts are in
    const remeasure = () => { if (!disposed) ScrollTrigger.refresh(); };
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(remeasure);
    whenLoaded(remeasure);

    if (RM) {
      // Calm: the same content arrives in the same order, as fades without travel
      const rows = '.stage-card, .compare-col li, .trust-row-item, .pipe-step, .cta-pills span, .footer-col';
      $$(`.sp, .reveal .lead, .eyebrow, .ev-card, .arch-detail, .route-summary, .diagram-frame, .workbench, ${rows}`).forEach(el => {
        gsap.from(el, { opacity: 0, duration: 0.7, ease: 'power1.out', clearProps: 'opacity', scrollTrigger: { trigger: el, start: 'top 90%', once: true } });
      });
      if (pipeRail && pipeBar) {
        ScrollTrigger.create({
          trigger: pipeRail, start: 'top 82%', once: true,
          onEnter: () => { pipeBar.style.transform = 'scaleX(1)'; pipeSteps.forEach(s => s.classList.add('on')); }
        });
      }
      return;
    }

    // Individual below-the-fold headline masked word reveals (hero stays unified during cross-fade)
    $$('.sp:not(.hero-title)').forEach((heading) => {
      const words = splitWords(heading);
      gsap.set(words, { yPercent: 112 });
      ScrollTrigger.create({
        trigger: heading,
        start: 'top 88%',
        once: true,
        onEnter: () =>
          gsap.to(words, {
            yPercent: 0,
            duration: 0.72,
            stagger: 0.04,
            ease: 'power3.out'
          })
      });
    });

    // Fix per-element scroll reveal so lower sections NEVER stay stuck invisible
    // Blocks made of rows or cards reveal item by item instead of as one slab.
    const STAGGER = [
      ['.compare-cols', '.compare-col-title, .compare-col li', 0.045],
      ['#platform-stages', '.stage-card', 0.11],
      ['.trust-list', '.trust-row-item', 0.10],
      ['.chip-row', '.chip', 0.05],
      ['#pipeline-rail', '.pipe-step', 0.07],
      ['.cta-pills', 'span', 0.06],
      ['.footer-cols', '.footer-col', 0.08]
    ];
    STAGGER.forEach(([box, items, each]) => {
      const root = $(box);
      if (!root) return;
      const els = [...root.querySelectorAll(items)];
      gsap.set(els, { opacity: 0, y: 24 });
      ScrollTrigger.create({
        trigger: root,
        start: 'top 86%',
        once: true,
        onEnter: () => gsap.to(els, {
          opacity: 1, y: 0, duration: 0.85, stagger: each, ease: 'power3.out', clearProps: 'transform,opacity'
        })
      });
    });

    // Diagrams assemble: nodes rise in reading order, then their connectors appear
    ['#arch-svg', '#routing-svg', '#constellation-svg'].forEach(id => {
      const svg = $(id);
      if (!svg) return;
      const nodes = [...svg.querySelectorAll('.svg-node')];
      const links = [...svg.querySelectorAll('.svg-link, .flow-pulses')];
      gsap.set(nodes, { opacity: 0, y: 14 });
      if (links.length) gsap.set(links, { opacity: 0 });
      const tl = gsap.timeline({ scrollTrigger: { trigger: svg, start: 'top 72%', once: true } })
        .to(nodes, { opacity: 1, y: 0, duration: 0.7, stagger: 0.08, ease: 'power3.out', clearProps: 'transform,opacity' });
      if (links.length) tl.to(links, { opacity: 1, duration: 0.6, stagger: 0.05, ease: 'power1.out', clearProps: 'opacity' }, 0.35);
    });

    // Supporting copy follows its headline rather than arriving with it
    $$('.reveal .lead, .reveal .chip-row, .arch-detail, .route-tabs, .route-summary, .ev-card, .cta-layout .ctas').forEach(el => {
      gsap.from(el, {
        opacity: 0, y: 20, duration: 0.9, delay: 0.18, ease: 'power3.out', clearProps: 'transform,opacity',
        scrollTrigger: { trigger: el, start: 'top 90%', once: true }
      });
    });

    // Oversized footer wordmark rises as the page ends
    if ($('.footer-mark-inner')) {
      gsap.fromTo('.footer-mark-inner', { yPercent: 34 }, {
        yPercent: 0, ease: 'none',
        scrollTrigger: { trigger: 'footer', start: 'top 92%', end: 'bottom bottom', scrub: 0.6 }
      });
    }

    $$('.reveal:not(.compare-cols):not(.trust-list):not(.diagram-frame)').forEach(el => {
      gsap.fromTo(
        el,
        { opacity: 0, y: 26 },
        {
          opacity: 1,
          y: 0,
          duration: 0.9,
          ease: 'power2.out',
          clearProps: 'transform',
          scrollTrigger: { trigger: el, start: 'top 88%', once: true }
        }
      );
    });

    if (!managedVeil) {
      // Direct return navigation without boot veil: subtle coordinated hero entrance
      gsap.from('#navbar', {
        opacity: 0,
        y: -14,
        duration: 0.65,
        ease: 'power2.out',
        clearProps: 'transform'
      });
      gsap.from('.hero-eyebrow, .hero-desc, .hero-desc-sub, .hero-ctas, .hero-signature', {
        opacity: 0,
        y: 16,
        duration: 0.72,
        stagger: 0.06,
        ease: 'power3.out',
        delay: 0.1,
        clearProps: 'transform'
      });
      gsap.from('.task-card-stage', {
        opacity: 0,
        y: 20,
        duration: 0.78,
        ease: 'power3.out',
        delay: 0.2,
        clearProps: 'transform'
      });
    }

    // Hero leaves in depth: copy and panel drift apart and dim as the sphere starts to dissolve
    if (window.innerWidth > 960) {
      gsap.timeline({ scrollTrigger: { trigger: '#hero', start: 'top top', end: 'bottom 30%', scrub: 0.5 } })
        .fromTo('.hero-copy', { y: 0, opacity: 1 }, { y: -46, opacity: 0.12, ease: 'power1.in' }, 0)
        .fromTo('.task-card-stage', { '--exit-y': '0px', '--exit-o': 1 }, { '--exit-y': '-96px', '--exit-o': 0.12, ease: 'power1.in' }, 0);
    }

    // Subtle parallax drift on architectural/routing/constellation frames
    $$('.diagram-frame').forEach(frame => {
      gsap.fromTo(
        frame,
        { y: 22 },
        {
          y: -18,
          ease: 'none',
          scrollTrigger: { trigger: frame, start: 'top bottom', end: 'bottom top', scrub: 0.8 }
        }
      );
    });

    // Scrubbed 8-stage pipeline progress beam
    if (pipeRail && pipeBar) {
      ScrollTrigger.create({
        trigger: pipeRail,
        start: 'top 82%',
        end: 'bottom 45%',
        scrub: 0.5,
        onUpdate: self => {
          const p = self.progress;
          pipeBar.style.transform = `scaleX(${p.toFixed(3)})`;
          pipeSteps.forEach((step, i) => {
            step.classList.toggle('on', p >= (i + 0.25) / pipeSteps.length);
          });
        }
      });
    }
  }

  /* Scripts are deferred in order, so the DOM is parsed and GSAP is loaded by now. If a vendor file
     is missing or an animation throws, nothing may stay invisible: undo whatever was hidden. */
  let choreography = null;
  try {
    if (gsap && ScrollTrigger) {
      ScrollTrigger.enable();
      choreography = gsap.context(initChoreography, root);
    } else initChoreography();
  } catch (err) {
    console.warn('Scroll animations were skipped:', err && err.message);
    if (ScrollTrigger) ScrollTrigger.getAll().forEach(t => t.kill());
    $$('[style]').forEach(el => { el.style.opacity = ''; el.style.transform = ''; });
  }

  // ---- 12. Footer Cursor-Following Gradient Reveal ----
  const footerMark = $('#footer-wordmark');
  if (footerMark && window.matchMedia('(hover: hover) and (pointer: fine)').matches) {
    const inner = footerMark.querySelector('.footer-mark-inner') || footerMark;
    let targetX = 0;
    let targetY = 0;
    let currentX = 0;
    let currentY = 0;
    let rafId = 0;
    let active = false;

    const updateRadius = () => {
      const rect = inner.getBoundingClientRect();
      const radius = Math.max(150, Math.min(340, rect.width * 0.22));
      footerMark.style.setProperty('--spot-r', `${radius.toFixed(0)}px`);
    };

    const tick = () => {
      if (disposed) return;
      const ease = RM ? 1 : 0.14;
      currentX += (targetX - currentX) * ease;
      currentY += (targetY - currentY) * ease;
      footerMark.style.setProperty('--spot-x', `${currentX.toFixed(1)}px`);
      footerMark.style.setProperty('--spot-y', `${currentY.toFixed(1)}px`);

      const settled = Math.abs(targetX - currentX) < 0.35 && Math.abs(targetY - currentY) < 0.35;
      if (active || !settled) {
        rafId = requestAnimationFrame(tick);
      } else {
        rafId = 0;
      }
    };

    const onEnter = (e) => {
      updateRadius();
      const rect = inner.getBoundingClientRect();
      targetX = currentX = e.clientX - rect.left;
      targetY = currentY = e.clientY - rect.top;
      footerMark.style.setProperty('--spot-x', `${currentX.toFixed(1)}px`);
      footerMark.style.setProperty('--spot-y', `${currentY.toFixed(1)}px`);
      footerMark.style.setProperty('--spot-opacity', '1');
      footerMark.classList.add('is-hovered');
      active = true;
      if (!rafId) rafId = requestAnimationFrame(tick);
    };

    const onMove = (e) => {
      const rect = inner.getBoundingClientRect();
      targetX = e.clientX - rect.left;
      targetY = e.clientY - rect.top;
      if (!active) {
        active = true;
        footerMark.style.setProperty('--spot-opacity', '1');
        footerMark.classList.add('is-hovered');
      }
      if (!rafId) rafId = requestAnimationFrame(tick);
    };

    const onLeave = () => {
      active = false;
      footerMark.style.setProperty('--spot-opacity', '0');
      footerMark.classList.remove('is-hovered');
    };

    footerMark.addEventListener('pointerenter', onEnter, { signal: ac.signal });
    footerMark.addEventListener('pointermove', onMove, { signal: ac.signal });
    footerMark.addEventListener('pointerleave', onLeave, { signal: ac.signal });
    window.addEventListener('resize', updateRadius, { passive: true, signal: ac.signal });
  }

  // ---- 13. Motion switch ----
  const motionBtn = $('#motion-toggle');
  if (motionBtn) {
    motionBtn.textContent = RM ? 'Motion: calm' : 'Motion: full';
    motionBtn.setAttribute('aria-pressed', String(!RM));
    const choose = mode => {
      try { localStorage.setItem('evidence-motion', mode); } catch { /* private window */ }
      const u = new URL(window.location.href);
      u.searchParams.set('motion', mode);          // carries the choice even if storage is blocked
      window.location.replace(u.href);
    };
    motionBtn.addEventListener('click', () => choose(RM ? 'full' : 'calm'));
    const note = $('#motion-note');
    if (note && RM && document.documentElement.dataset.motionFrom === 'system') {
      note.hidden = false;
      $('#motion-note-on')?.addEventListener('click', () => choose('full'));
      $('#motion-note-keep')?.addEventListener('click', () => {
        note.hidden = true;
        try { localStorage.setItem('evidence-motion', 'calm'); } catch { /* private window */ }
      });
    }
  }

  return function disposeLanding() {
    disposed = true;
    ac.abort();
    clearHeroTimers();
    clearTimeout(heroResetTimer);
    clearTimeout(toastTimer);
    routeTimers.forEach(clearTimeout);
    timers.forEach(clearTimeout);
    frames.forEach(cancelAnimationFrame);
    choreography?.revert();
    if (ScrollTrigger) {
      ScrollTrigger.getAll().forEach(t => t.kill());
      ScrollTrigger.disable();            // also drops its own scroll listener and polling timer
    }
    document.body.classList.remove('in-evidence');
  };
}
