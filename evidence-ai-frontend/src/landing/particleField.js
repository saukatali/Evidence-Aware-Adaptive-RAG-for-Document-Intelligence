/* =========================================================================
   EVIDENCEAI — WebGL Particle Engine
   One persistent canvas, one particle population, nine formations.

   How it works
   1. Every formation is generated once and lives in its own static GPU buffer.
      Particle i is the same particle in all nine, so it keeps its colour, size
      and identity while it travels.
   2. A single continuous value, `flow` (0 … 8), says where the page is.
      floor(flow) and floor(flow)+1 are the two bound formations and the
      fraction is the morph amount. initLanding.js drives it from scroll position, so
      the morph scrubs forwards and backwards and can never queue or pop.
   3. All motion (rotation, orbits, ribbon flow, ember drift, comet pulses,
      cursor cavity) is computed in the vertex shader. Nothing is uploaded to
      the GPU while scrolling.
   ========================================================================= */

/**
 * Starts the engine on the page's #bg-canvas and returns its control API.
 * Call `dispose()` on the returned object when the homepage unmounts: it stops the loop, removes
 * every listener and gives the WebGL context back to the browser.
 */
export function createParticleField() {
  let canvas = document.getElementById('bg-canvas');
  const glowEl = document.getElementById('ambient-glow');
  if (!canvas) return null;

  // 'calm' or 'full'. Decided once, in motionMode.js, from the visitor's own choice or the system setting.
  const CALM = document.documentElement.dataset.motion === 'calm';
  const PACE = CALM ? 0.3 : 1;       // calm mode keeps everything visible and turning, but slowly

  /* Rendering profiles. Every profile shows the same nine shapes with about the same number of
     lit dots; what changes is spare particles, trails and resolution.
       count  : share of the population that is processed
       res    : highest canvas pixels per CSS pixel (never below 1, so dots stay sharp)
       mp     : ceiling for the whole canvas, in megapixels
       echoes : trail copies                                                             */
  const PROFILES = {
    high: { count: 1, res: 2, mp: 8.3, echoes: 3 },
    balanced: { count: 0.76, res: 1.25, mp: 4.2, echoes: 1 },
    compatibility: { count: 0.54, res: 1, mp: 2.4, echoes: 0 }
  };
  // The steps the governor moves along: resolution goes first, dot count last.
  const LADDER = [
    { name: 'high', res: 1 }, { name: 'high', res: 0.75 },
    { name: 'balanced', res: 1 }, { name: 'balanced', res: 0.8 },
    { name: 'compatibility', res: 1 }
  ];
  const forced = new URLSearchParams(location.search).get('quality');
  const locked = Object.prototype.hasOwnProperty.call(PROFILES, forced);
  let level = locked ? LADDER.findIndex(l => l.name === forced) : 0;
  let DPR = 1;

  // Sized for the largest this window could become, so a page opened in a small window and then
  // maximised has the same particles as one opened maximised. CPU and memory guesses are not used:
  // browsers round and hide them, and they say nothing about the GPU.
  const populationFor = w => w >= 1360 ? 26000 : w >= 1024 ? 20000 : w >= 720 ? 13000 : 8000;

  const FORMS = 9;
  const laptop = !window.matchMedia || window.matchMedia('(any-pointer: fine)').matches;
  const N = populationFor(laptop ? 1360 : Math.max(window.innerWidth, (window.screen && window.screen.availWidth) || 0));
  let drawN = Math.min(N, populationFor(window.innerWidth));   // eased towards wantN()
  const wantN = () => Math.max(3400, Math.round(Math.min(N, populationFor(W)) * PROFILES[LADDER[level].name].count));

  // Mostly ivory and ash, with ember accents. The contrast between neutral and orange dots is
  // what makes the field read as separate points in space rather than as one orange texture.
  const PALETTE_HEX = ['#F3EEE6', '#B7B2AD', '#F4552E', '#C4401F', '#F3A24E'];
  const PALETTE_CDF = [0.36, 0.60, 0.85, 0.93, 1.0];
  const PAL = PALETTE_HEX.map(h => [
    parseInt(h.slice(1, 3), 16) / 255,
    parseInt(h.slice(3, 5), 16) / 255,
    parseInt(h.slice(5, 7), 16) / 255
  ]);

  // Deterministic pseudo-random helper so formations stay balanced across resizes
  let rngState = 42197;
  function rand() {
    rngState = (rngState * 1664525 + 1013904223) >>> 0;
    return rngState / 4294967296;
  }

  // Per-particle immutable attributes
  const U = new Float32Array(N);
  const V = new Float32Array(N);
  const OX = new Float32Array(N);
  const OY = new Float32Array(N);
  const R1 = new Float32Array(N);
  const R2 = new Float32Array(N);
  const K = new Uint8Array(N);
  const LAY = new Uint8Array(N); // 0 = sharp core, 1 = mid haze, 2 = ambient far dust
  const PERM = new Uint32Array(N); // Shuffled Fibonacci indices so ANY prefix drawN is a full 360° sphere!
  const aRef = new Float32Array(N * 4); // seed, layer, pointSize, baseAlpha
  const aCol = new Float32Array(N * 3);

  for (let i = 0; i < N; i++) {
    PERM[i] = i;
  }
  for (let i = N - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    const tmp = PERM[i];
    PERM[i] = PERM[j];
    PERM[j] = tmp;
  }

  for (let i = 0; i < N; i++) {
    U[i] = rand();
    V[i] = rand();
    OX[i] = rand() - 0.5;
    OY[i] = rand() - 0.5;
    R1[i] = rand();
    R2[i] = rand();
    K[i] = i % 24;

    const r = rand();
    const layer = r < 0.58 ? 0 : r < 0.94 ? 1 : 2;
    LAY[i] = layer;
    const q = rand();

    // Even-sized, crisp dots with a thin tail of larger sparks
    const size =
      layer === 0 ? 2.00 + Math.pow(q, 2.6) * 1.55 :
        layer === 1 ? 1.75 + Math.pow(q, 2.2) * 1.00 :
          1.45 + q * 0.80;

    const alpha =
      layer === 0 ? 0.62 + rand() * 0.38 :
        layer === 1 ? 0.50 + rand() * 0.40 :
          0.34 + rand() * 0.34;

    aRef[i * 4] = rand();
    aRef[i * 4 + 1] = layer;
    aRef[i * 4 + 2] = size;
    aRef[i * 4 + 3] = alpha;

    const p = rand();
    let ci = 0;
    while (p > PALETTE_CDF[ci] && ci < PAL.length - 1) ci++;
    const col = PAL[ci];
    const boost = layer === 0 ? 1.02 : layer === 1 ? 0.82 : 0.70;
    aCol[i * 3] = Math.min(1, col[0] * boost);
    aCol[i * 3 + 1] = Math.min(1, col[1] * boost);
    aCol[i * 3 + 2] = Math.min(1, col[2] * boost);
  }

  /* Evidence graph: a real 3D network around the hub, in #constellation-svg viewBox units.
     Every document sits at its own height (y) and its own bearing (az), so when the network
     turns no two documents ever collapse onto one point. The same positions drive the particles
     (vertex shader), the dashed links, and the SVG anchors and labels (placeEvNodes), which is
     what keeps all of them attached to each other through the full rotation. */
  const EV_VB_W = 820;
  const EV_VB_H = 700;
  const EV_HUB_CX = 410;
  const EV_HUB_CY = 348;
  const EV_HUB_RING_R = 60;
  const EV_LENS = 1000;                    // perspective distance: near clusters ~1.5x far ones
  const EV_TURN = 2 * Math.PI / 45;        // one full turn every 45 s
  // kind: 0 = cited claim, 1 = indexed corpus passage, 2 = no source found. Index = data-ev-node.
  const EV_NODES = [
    { az: 150, y: 212, rad: 130, ringR: 20, cloudR: 60, density: 1.00, kind: 0 },  // POLICY.PDF · P.4 [1]
    { az: 30, y: 138, rad: 210, ringR: 20, cloudR: 64, density: 1.00, kind: 0 },   // POLICY.PDF · P.5 [2]
    { az: 90, y: -186, rad: 170, ringR: 20, cloudR: 62, density: 1.00, kind: 0 },  // TERMS.TXT · P.1 [3]
    { az: 270, y: -120, rad: 215, ringR: 20, cloudR: 64, density: 1.00, kind: 0 }, // HANDBOOK.DOCX · P.31 [4]
    { az: 0, y: -256, rad: 34, ringR: 18, cloudR: 42, density: 0.40, kind: 2 },    // NO SOURCE FOUND (honestly sparser)
    { az: 330, y: 66, rad: 240, ringR: 20, cloudR: 60, density: 0.85, kind: 1 },   // HANDBOOK.DOCX · P.36
    { az: 210, y: -54, rad: 240, ringR: 20, cloudR: 60, density: 0.85, kind: 1 }   // TERMS.TXT · P.3
  ].map(n => ({
    ...n,
    x: Math.cos(n.az * Math.PI / 180) * n.rad,
    z: Math.sin(n.az * Math.PI / 180) * n.rad
  }));

  // Deterministic Box-Muller Gaussian helper (uncorrelated organic distributions)
  function gauss(u1, u2) {
    const a = Math.max(1e-5, u1);
    return Math.sqrt(-2.0 * Math.log(a)) * Math.cos(6.28318530718 * u2);
  }

  // Additional deterministic RNG stream strictly for Evidence radial clouds & sparks
  let evRngState = 918273;
  function evRand() {
    evRngState = (evRngState * 1664525 + 1013904223) >>> 0;
    return evRngState / 4294967296;
  }

  // Evidence graph GPU attributes (per particle)
  // evAttr:     node (0 = hub, 1..7), role (see EV_* below), speed, phase / position along link
  // evEnd:      3D position of the node this particle belongs to
  // evRandAttr: spread, seed, colour (0 coral 1 amber 2 ivory 3 warn 4 copper), brightness
  const EV_CLOUD = 0, EV_LINK = 1, EV_RING = 2, EV_DUST = 3, EV_PULSE = 4;
  const EV_BEADS = 11;                     // a travelling pulse is a head plus a short tail of points
  const evAttr = new Float32Array(N * 4);
  const evEnd = new Float32Array(N * 3);
  const evRandAttr = new Float32Array(N * 4);

  // Dashed links, hub to document, in the same 3D space
  const evDashVerts = [];
  const evDashMeta = [];
  EV_NODES.forEach((nd, s) => {
    const len = Math.hypot(nd.x, nd.y, nd.z);
    const step = 10.5, dash = 5.2, end = len - nd.ringR;
    for (let d = 0; d + dash < end; d += step) {
      [d, d + dash].forEach(at => {
        const t = at / len;
        evDashVerts.push(nd.x * t, nd.y * t, nd.z * t);
        evDashMeta.push(s, t, nd.kind, 1.0);
      });
    }
  });
  const evDashArr = new Float32Array(evDashVerts);
  const evDashMetaArr = new Float32Array(evDashMeta);
  const EV_DASH_COUNT = evDashArr.length / 3;

  // Build weighted spoke lookup table so radial clouds & streams maintain balanced organic density
  const EV_SPOKE_CDF = [];
  {
    const weights = EV_NODES.map(n => n.density);
    const total = weights.reduce((a, b) => a + b, 0);
    let acc = 0;
    for (let i = 0; i < weights.length; i++) {
      acc += weights[i] / total;
      EV_SPOKE_CDF.push(acc);
    }
  }
  function pickEvSpoke(u) {
    for (let i = 0; i < EV_SPOKE_CDF.length; i++) {
      if (u <= EV_SPOKE_CDF[i]) return i;
    }
    return EV_NODES.length - 1;
  }

  let W = window.innerWidth;
  let H = window.innerHeight;
  let gl = null;
  let pProg = null, evLineProg = null;
  let pLoc = {}, elLoc = {};
  let bForm = [];                       // one static vec4 buffer per formation
  let cpuForm = [];                     // kept only for the Canvas 2D fallback
  let bpRef, bpCol, bpEv, bpEvEnd, bpEvRand;
  let bElPos, bElMeta;

  const isMobile = () => W < 960;

  // Live SVG anchor geometry (measured directly against DOM rects)
  let archBox = { cx: 0, cy: 0, w: 620, h: 430 };
  let evBox = { cx: 0, cy: 0, w: EV_VB_W, h: EV_VB_H, scale: 1 };
  let platCx = 0, routeCx = 0;


  function measureEvAnchor() {
    const el = document.getElementById('constellation-svg');
    if (!el) return;
    const er = el.getBoundingClientRect();
    if (er.width < 20 || er.height < 20) return;
    const s = Math.min(er.width / EV_VB_W, er.height / EV_VB_H);
    // Match SVG preserveAspectRatio="xMidYMid meet" center & uniform scale exactly
    const cx = (er.left + er.width * 0.5) - W * 0.5;
    const cy = H * 0.5 - (er.top + er.height * 0.5);
    evBox = { cx, cy, w: er.width, h: er.height, scale: s };
  }

  function measureSectionAnchors() {
    const measureEl = elId => {
      const el = document.getElementById(elId);
      if (!el) return null;
      const er = el.getBoundingClientRect();
      if (er.width < 20 || er.height < 20) return null;
      return {
        cx: (er.left + er.width * 0.5) - W * 0.5,
        cy: H * 0.5 - (er.top + er.height * 0.5),
        w: er.width,
        h: er.height
      };
    };
    const p = measureEl('platform-stages');
    if (p) platCx = p.cx;
    const r = measureEl('routing-svg');
    if (r) routeCx = r.cx;
    const a = measureEl('arch-svg');
    if (a) archBox = a;
    measureEvAnchor();
  }

  let liveAnchorDirty = true;
  const onScrollSync = () => { liveAnchorDirty = true; };
  window.addEventListener('scroll', onScrollSync, { passive: true });

  // Shader motion modes
  const M_SPIN = 0, M_RIBBON = 1, M_SPHERE = 2, M_EMBER = 3, M_PLANET = 4, M_SLAB = 5;

  /* Per-formation parameters
     cx, cy : centre offset from the viewport centre, px
     rs     : spin speed, rad/s (ember mode: rise speed)
     fl     : motion mode (see above)
     R      : reference radius, px — also normalises depth shading
     vis    : overall opacity
     dn     : share of the population that is lit in this formation
     pa, pk : comet-pulse strength and pulses per path
     gl     : strength of the soft ambient glow behind the formation
     sz     : dot size          wm : warmth of the colour mix
     tr     : motion-trail strength
     Every value is interpolated per particle during a morph.              */
  function getParams(f) {
    const m = isMobile();
    // Below 1024px the field sits behind full-width copy: dim it so text stays readable.
    const tv = W < 1024 ? 0.5 : 1.0;
    switch (f) {
      case 0: // Hero — large volumetric sphere, left edge running behind the headline
        return {
          cx: m ? 0 : W * 0.014, cy: m ? H * 0.07 : -H * 0.004, rs: 0.07, fl: M_SPHERE,
          R: m ? Math.min(W * 0.44, 235) : Math.min(W * 0.245, H * 0.39),
          vis: 0.92 * tv, dn: 0.54, pa: 0.20, pk: 1, gl: 1.0, sz: 1.0, wm: 0.03, tr: 0
        };
      case 1: // Problem — the sphere breaks up into a rising plume of embers
        return { cx: 0, cy: 0, rs: 0.013, fl: M_EMBER, R: 420, vis: 0.95 * tv, dn: 0.6, pa: 0.0, pk: 1, gl: 0.45, sz: 1.0, wm: 0.35, tr: 0.55 };
      case 2: // Platform — the embers regroup into a halo sphere behind the stage rows
        return {
          cx: m ? 0 : (platCx || W * 0.215), cy: m ? 0 : -H * 0.032, rs: -0.06, fl: M_SPHERE,
          R: m ? Math.min(W * 0.46, 260) : Math.min(W * 0.27, H * 0.43),
          vis: 0.62 * tv, dn: 0.52, pa: 0.35, pk: 1, gl: 0.7, sz: 0.92, wm: 0.03, tr: 0
        };
      case 3: { // Architecture — rounded 3D block turning slowly around the 8-stage diagram
        const lim = H * 0.5;
        return {
          cx: archBox.cx, cy: Math.max(-lim, Math.min(lim, archBox.cy)), rs: 0.0, fl: M_SLAB,
          R: Math.max(150, archBox.w * 0.46), vis: 0.6 * tv, dn: 0.72, pa: 0.0, pk: 1, gl: 0.55, sz: 0.92, wm: 0.03, tr: 0
        };
      }
      case 4: // Adaptive routing — double-helix particle ribbon
        return {
          cx: m ? 0 : (routeCx || W * 0.22), cy: 0, rs: 0.30, fl: M_SPIN,
          R: m ? W * 0.30 : Math.min(W * 0.125, H * 0.25), vis: 0.8 * tv, dn: 0.62, pa: 0.5, pk: 3, gl: 0.6, sz: 1.0, wm: 0.14, tr: 0.45
        };
      case 5: // Evidence graph — pixel-locked to the constellation SVG
        return {
          cx: evBox.cx, cy: evBox.cy, rs: 0.0, fl: M_SPIN,
          R: Math.max(180, (evBox.scale || 1) * 320), vis: 1.0, dn: 1.0, pa: 0.0, pk: 1, gl: 0.0, sz: 1.0, wm: 0.2, tr: 0
        };
      case 6: // Workspace — wide twisting ribbon carrying particles left to right
        return { cx: 0, cy: H * 0.06, rs: 0, fl: M_RIBBON, R: Math.min(H * 0.20, 200), vis: 0.95 * tv, dn: 0.95, pa: 0.8, pk: 3, gl: 0.4, sz: 0.95, wm: 0.2, tr: 0.45 };
      case 7: // Trust — sparse, quiet field (readability first)
        return { cx: 0, cy: 0, rs: 0.004, fl: M_EMBER, R: 420, vis: 0.62 * tv, dn: 0.17, pa: 0.0, pk: 1, gl: 0.0, sz: 0.9, wm: 0.1, tr: 0 };
      default: // Final CTA — dense core with three independently orbiting rings
        return {
          cx: m ? 0 : W * 0.225, cy: m ? 0 : -H * 0.02, rs: 0.11, fl: M_PLANET,
          R: m ? Math.min(W * 0.46, 320) : Math.min(W * 0.205, H * 0.40), vis: 0.82 * tv, dn: 0.56, pa: 0.6, pk: 2, gl: 0.9, sz: 0.98, wm: 0.14, tr: 0.45
        };
    }
  }

  // Same number of lit dots whatever the profile: process fewer, light a larger share of them
  const litShare = dn => Math.min(1, dn * Math.min(N, populationFor(W)) / drawN);

  // If even that is not enough, the remaining dots grow and brighten a little to hold the shape
  const holdUp = dn => Math.min(1.28, Math.pow(Math.max(1, dn * Math.min(N, populationFor(W)) / drawN), 0.45));

  /* Build one formation. out = vec4 per particle:
       xyz  position in that formation's local space
       w    path coordinate for comet pulses: floor = strand/ring id, fract = 0..1 along it
            (-1 = not on a path)                                                          */
  function fillParticles(f, out) {
    const P = getParams(f);
    const R = P.R;

    // Reset Evidence RNG strictly when building formation 5 so layout stays organic & stable
    if (f === 5) evRngState = 731947;

    const GOLDEN = 2.3999632297;

    for (let i = 0; i < N; i++) {
      let x = 0, y = 0, z = 0, w = -1;
      const u = U[i], v = V[i], k = K[i], l = LAY[i];

      if (f === 0 || f === 2) {
        // SPHERE: shuffled golden-angle shell + volumetric interior.
        // PERM[i] keeps coverage uniform for any drawN, so the governor can never slice it.
        const fi = PERM[i];
        const yUnit = 1.0 - 2.0 * ((fi + 0.5) / N);
        let ny = yUnit + OY[i] * 0.06;
        if (ny > 1) ny = 2 - ny; else if (ny < -1) ny = -2 - ny;   // reflect at the poles
        const ring = Math.sqrt(Math.max(0.0, 1.0 - ny * ny));
        const theta = GOLDEN * fi + OX[i] * 0.22;
        const rad = R1[i] < 0.86 ? R * (0.955 + 0.045 * R2[i])      // defined shell
          : R1[i] < 0.97 ? R * (0.45 + 0.48 * Math.sqrt(R2[i]))      // sparse interior
            : R * (1.0 + R2[i] * R2[i] * 0.10);                      // a few strays outside
        x = Math.cos(theta) * ring * rad;
        y = ny * rad;
        z = Math.sin(theta) * ring * rad;
        w = Math.min(0.999, Math.max(0, 0.5 + 0.5 * ny));   // pulse = soft band of light climbing the sphere
      } else if (f === 1) {
        // EMBERS: unit box, wrapped and advected in the shader. A plume leans from lower
        // right to upper centre; the rest is loose drift. Copy on the left stays quiet.
        const g = gauss(Math.max(1e-4, R1[i]), R2[i]);
        y = v - 0.5;
        if (k < 17) x = 0.20 - y * 0.34 + Math.sin(y * 7.0) * 0.045 + g * (0.022 + 0.070 * (y + 0.5));
        else x = u - 0.5;
        z = OX[i];
      } else if (f === 7) {
        x = u - 0.5; y = v - 0.5; z = OX[i];
      } else if (f === 3) {
        // ARCHITECTURE: hollow-ish rounded block, so its faces read as it turns
        const hw = archBox.w * 0.45, hh = archBox.h * 0.51, hd = Math.min(hw * 0.66, 220);
        let sx = u * 2 - 1, sy = v * 2 - 1, sz = R1[i] * 2 - 1;
        if (k < 17) {
          // project onto a face, chosen in proportion to its area
          const aF = hw * hh, aT = hw * hd, aS = hh * hd, t = R2[i] * (aF + aT + aS);
          const side = OX[i] > 0 ? 1 : -1;
          if (t < aF) sz = side; else if (t < aF + aT) sy = side; else sx = side;
        }
        x = sx * hw; y = sy * hh; z = sz * hd;
        // round the corners
        const c = Math.min(hw, hh, hd) * 0.30;
        const ix = Math.max(-(hw - c), Math.min(hw - c, x));
        const iy = Math.max(-(hh - c), Math.min(hh - c, y));
        const iz = Math.max(-(hd - c), Math.min(hd - c, z));
        const dx = x - ix, dy = y - iy, dz = z - iz, d = Math.hypot(dx, dy, dz);
        if (d > c) { x = ix + dx / d * c; y = iy + dy / d * c; z = iz + dz / d * c; }
        const j = l === 2 ? 46 : 13;
        x += OX[i] * j; y += OY[i] * j; z += (V[i] - 0.5) * j;
      } else if (f === 4) {
        // ROUTING: two particle ribbons, 3 turns each, taller than the viewport
        const strand = k % 2;
        const a = u * 19.0 + (strand ? Math.PI : 0);
        const g1 = gauss(Math.max(1e-4, R1[i]), R2[i]);
        const g2 = gauss(Math.max(1e-4, R2[i]), v);
        const loose = l === 2 ? 10 : 1.0;
        const rr = R + g1 * 6.2 * loose;
        x = Math.cos(a) * rr;
        z = Math.sin(a) * rr;
        y = (0.5 - u) * H * 1.14 + g2 * 5.4 * loose;
        w = l === 2 ? -1 : strand + Math.min(0.999, u);

      } else if (f === 5) {
        // EVIDENCE GRAPH. Far fewer lit points than the other shapes: each one has to read as a
        // separate dot on black. The rest wait, dark, inside the clusters until the next morph.
        // Uses the first particles in the list, so every profile draws the identical graph.
        const lit = W >= 1024 ? 6600 : W >= 720 ? 5200 : 3200;
        const t = i / lit;
        const pulses = EV_NODES.length * 3 * EV_BEADS;
        let role = EV_CLOUD, sIdx = pickEvSpoke(evRand()), speed = 0, phase = evRand();
        let spread = 0, col = 0, bright = 0, node = 0, ex = 0, ey = 0, ez = 0;
        const seed = evRand();
        const c = evRand();
        // orange leads, amber and copper support, warm white only as highlights
        col = c < 0.42 ? 0 : c < 0.58 ? 1 : c < 0.68 ? 4 : 2;
        // three brightness tiers keep the field from looking like one even texture
        const b = evRand();
        const tier = b < 0.30 ? 1.0 : b < 0.72 ? 0.76 : 0.50;

        const onSphere = r => {
          const yy = 1 - 2 * evRand(), th = evRand() * 6.28318530718, rr = Math.sqrt(1 - yy * yy);
          x = Math.cos(th) * rr * r; y = yy * r; z = Math.sin(th) * rr * r;
        };

        if (i < pulses) {
          // Energy: bright heads with a tapering tail, document -> evidence
          const id = i;
          sIdx = Math.floor(id / (3 * EV_BEADS));
          role = EV_PULSE;
          phase = (Math.floor(id / EV_BEADS) % 3) / 3 + sIdx * 0.137;
          spread = id % EV_BEADS;
          speed = 0.15 + sIdx * 0.008;
          col = EV_NODES[sIdx].kind === 2 ? 3 : 1;
          bright = 1;
        } else if (t < 0.07) {
          role = EV_DUST;                                   // sparse, dim background
          onSphere(150 + Math.sqrt(evRand()) * 260);
          y *= 0.72;
          bright = 0.16 + evRand() * 0.20;
        } else if (t < 0.10) {
          role = EV_RING;
          speed = (evRand() < 0.5 ? 1 : -1) * (0.05 + evRand() * 0.07);
          spread = EV_HUB_RING_R + gauss(evRand(), evRand()) * 1.6;
          bright = 0.55 + evRand() * 0.45;
        } else if (t < 0.23) {
          onSphere(EV_HUB_RING_R * (0.25 + 1.30 * Math.pow(evRand(), 0.62)));   // hub cluster
          speed = 0.05 + evRand() * 0.05;
          bright = tier * 0.85;
        } else if (t < 0.54) {
          role = EV_LINK;                                   // thin particle arm
          speed = (evRand() < 0.8 ? -1 : 1) * (0.012 + evRand() * 0.022);
          spread = Math.min(2.4, Math.abs(gauss(evRand(), evRand())));
          bright = tier;
        } else {
          const nd = EV_NODES[sIdx];
          onSphere(nd.cloudR * (0.30 + 0.75 * Math.pow(evRand(), 0.48)));       // document cluster
          speed = (sIdx % 2 ? 1 : -1) * (0.07 + evRand() * 0.05);
          bright = t < 1 ? tier : 0;
        }
        const hub = role === EV_RING || role === EV_DUST || (role === EV_CLOUD && t < 0.23);
        if (!hub) {
          const nd = EV_NODES[sIdx];
          node = sIdx + 1; ex = nd.x; ey = nd.y; ez = nd.z;
          if (nd.kind === 2) { col = c < 0.6 ? 3 : 4; bright *= 0.8; }
        }
        evAttr.set([node, role, speed, phase], i * 4);
        evEnd.set([ex, ey, ez], i * 3);
        evRandAttr.set([spread, seed, col, bright], i * 4);
      } else if (f === 6) {
        // WORKSPACE: sheet coordinates only — the shader bends, twists and advects them
        x = u - 0.5;
        const e = v * 2 - 1;
        y = k < 8 ? Math.sign(e) * (1 - Math.abs(e) * 0.16) : e;  // brighter edges define the ribbon
        z = (l === 2 ? 60 : 9) * (R1[i] - 0.5);
        w = u * 0.999;
      } else {
        // FINAL CTA: dense core + three rings. Rings are stored flat; the shader orbits,
        // tilts and precesses each one.
        if (k < 7) {
          const ph = Math.acos(2 * v - 1), th = u * 6.283185;
          const cr = R * 0.31 * Math.pow(R2[i], 0.42);
          x = Math.sin(ph) * Math.cos(th) * cr;
          y = Math.cos(ph) * cr;
          z = Math.sin(ph) * Math.sin(th) * cr;
        } else {
          const id = k < 14 ? 0 : k < 19 ? 1 : 2;
          const a = u * 6.283185;
          const g1 = gauss(Math.max(1e-4, R1[i]), R2[i]);
          const loose = l === 2 ? 3.2 : 1.0;
          const rr = R * [1.0, 0.68, 0.84][id] + g1 * R * 0.014 * loose;
          x = Math.cos(a) * rr;
          y = Math.sin(a) * rr;
          z = OY[i] * R * 0.05 * loose;
          w = id + Math.min(0.999, u);
        }
      }

      out[i * 4] = x;
      out[i * 4 + 1] = y;
      out[i * 4 + 2] = z;
      out[i * 4 + 3] = w;
    }
  }

  // ---- GLSL Shaders (GLSL ES 1.00 strictly compliant, highp VS precision) ----
  const P_VS = `
    precision highp float;
    attribute vec4 aA, aB;
    attribute vec3 aC;
    attribute vec4 aR, aEv, aEvRand;
    attribute vec3 aEvEnd;
    uniform vec2 uRes, uMouse, uPar, uEvOrigin;
    uniform float uDPR, uT, uMix, uYaw, uIntro, uAlpha, uRadius, uMouseRadius, uMouseAmt;
    uniform float uEvSide, uEvScale;
    uniform vec3 uEvView;     // turn, tilt, how strongly any node is hovered
    uniform float uEvNode[7]; // emphasis per document, eased on the CPU
    uniform vec4 uCA, uCB; // centre.xy, spin, motion mode
    uniform vec4 uFA, uFB; // radius, lit share, pulse strength, pulses per path
    uniform vec4 uGA, uGB; // dot size, warmth, trail strength, opacity
    uniform vec2 uGhost;   // trail echo: index (0 = the particle itself), strength
    uniform float uCam, uSwirl;
    varying vec3 vC;
    varying float vA;
    varying float vEvMode;

    vec3 rotY(vec3 p, float a) {
      float c = cos(a), s = sin(a);
      return vec3(c * p.x + s * p.z, p.y, -s * p.x + c * p.z);
    }

    vec3 rotX(vec3 p, float a) {
      float c = cos(a), s = sin(a);
      return vec3(p.x, c * p.y - s * p.z, s * p.y + c * p.z);
    }

    // Written out rather than indexed: older drivers are unreliable with computed array indices
    float nodeAmt(float i) {
      if (i < 0.5) return uEvNode[0];
      if (i < 1.5) return uEvNode[1];
      if (i < 2.5) return uEvNode[2];
      if (i < 3.5) return uEvNode[3];
      if (i < 4.5) return uEvNode[4];
      if (i < 5.5) return uEvNode[5];
      return uEvNode[6];
    }

    vec2 rot2(vec2 p, float a) {
      float c = cos(a), s = sin(a);
      return vec2(c * p.x - s * p.y, s * p.x + c * p.y);
    }

    // Local formation coordinates -> animated, screen-centred world position
    vec3 place(vec4 a, vec4 cf, vec4 fx, float sd, float ly) {
      vec3 q = a.xyz;
      float fl = cf.w;
      if (fl > 4.5) {
        // Block: slow sway so its side and top faces open and close
        float ya = sin(uT * 0.23) * 0.52 + uPar.x * 0.006;
        float pi = 0.22 + sin(uT * 0.17 + 1.0) * 0.12 - uPar.y * 0.006;
        q = rotX(rotY(q, ya), pi);
      } else if (fl > 3.5) {
        // Planet: counter-rotating core, each ring orbits in its own precessing plane
        if (a.w < 0.0) {
          q = rotY(q, -uT * 0.22) * (1.0 + 0.025 * sin(uT * 0.8));
        } else {
          float id = floor(a.w + 0.0001);
          float dir = (id > 0.5 && id < 1.5) ? -1.0 : 1.0;
          q.xy = rot2(q.xy, uT * (0.10 + 0.035 * id) * dir);
          float tx = id < 0.5 ? 0.62 : (id < 1.5 ? 0.16 : 1.22);
          float tz = id < 0.5 ? -0.42 : (id < 1.5 ? 0.30 : 0.86);
          q = rotX(q, tx + sin(uT * 0.11 + id * 2.1) * 0.12);
          q.xy = rot2(q.xy, tz + sin(uT * 0.08 + id * 1.3) * 0.08);
          q = rotY(q, sin(uT * cf.z + id * 0.5) * 0.62 + uYaw * 0.2);
        }
      } else if (fl > 2.5) {
        // Embers: wrap vertically, meander sideways
        float yy = fract(a.y + 0.5 + uT * cf.z * (0.45 + 1.1 * sd)) - 0.5;
        q = vec3(a.x * uRes.x * 1.2, yy * uRes.y * 1.25, a.z * 760.0);
        q.x += sin(q.y * 0.0052 + uT * 0.21 + sd * 5.0) * 44.0
             + sin(q.y * 0.0131 - uT * 0.33 + a.z * 9.0) * 15.0;
      } else if (fl > 1.5) {
        // Sphere: steady spin on a tilted axis; overall silhouette stays circular
        q = rotY(q, uT * cf.z + uYaw);
        q = rotX(q, 0.20 + sin(uT * 0.14) * 0.06);
      } else if (fl > 0.5) {
        // Ribbon: particles travel along it while the sheet twists
        float s = fract(a.x + 0.5 + uT * 0.011) - 0.5;
        float th = s * 6.4 + uT * 0.26;
        float wd = fx.x * (0.55 + 0.45 * cos(s * 6.2831853));
        q.x = s * uRes.x * 1.3;
        q.y = sin(s * 6.6 + 0.5 + sin(uT * 0.18) * 0.35) * uRes.y * 0.27 + s * uRes.y * 0.22 + cos(th) * a.y * wd + a.z;
        q.z = sin(th) * a.y * wd * 1.5 + cos(s * 4.0 + uT * 0.22) * 60.0;
      } else {
        q = rotY(q, uT * cf.z + uYaw);
      }
      q += vec3(
        sin(uT * 0.34 + sd * 41.0 + a.y * 0.011),
        cos(uT * 0.29 + sd * 53.0 + a.x * 0.010),
        sin(uT * 0.25 + sd * 29.0 + a.z * 0.009)
      ) * (1.8 + ly * 1.4);
      return q + vec3(cf.xy, 0.0);
    }

    // Comet travelling along a path: bright head, long luminous tail
    float comet(float w, vec4 fx, float fl) {
      if (w < 0.0 || fx.z < 0.01) return 0.0;
      float u = fract(w);
      if (fl > 1.5 && fl < 2.5) {
        float d = fract(u - uT * 0.085) - 0.5;
        return exp(-d * d * 70.0) * fx.z;
      }
      float ph = fract(u * fx.w - uT * 0.17 + floor(w) * 0.37);
      return (exp(-(1.0 - ph) * 8.0) + exp(-ph * 90.0)) * fx.z;
    }

    void main() {
      float sd = aR.x;
      float ly = aR.y;
      float m = smoothstep(0.0, 1.0, clamp(uMix * 1.65 - sd * 0.65, 0.0, 1.0));
      vec3 p = mix(place(aA, uCA, uFA, sd, ly), place(aB, uCB, uFB, sd, ly), m);
      // Evidence weight follows this particle's own morph, so it joins and leaves the graph individually
      float evMix = uEvSide > 1.5 ? m : (uEvSide > 0.5 ? 1.0 - m : 0.0);
      float pulse = mix(comet(aA.w, uFA, uCA.w), comet(aB.w, uFB, uCB.w), m);
      float hk = fract(sd * 113.7);
      float lit = mix(step(hk, uFA.y), step(hk, uFB.y), m);

      // Evidence graph: one rigid 3D network (shared turn and tilt) with life inside each part
      vec3 evCol = vec3(0.0);
      float evPx = 0.0, evA = 0.0;
      vEvMode = evMix;
      if (evMix > 0.001) {
        float role = aEv.y, ph = aEv.w, seed = aEvRand.y, spread = aEvRand.x;
        vec3 raw = uEvSide > 1.5 ? aB.xyz : aA.xyz;
        float emph = aEv.x > 0.5 ? nodeAmt(aEv.x - 1.0) : 0.0;
        float quiet = 1.0 - 0.50 * uEvView.z * (aEv.x > 0.5 ? 1.0 - emph : 0.35);
        float a = aEvRand.w * quiet * (1.0 + emph * 0.70);
        float px = 2.05 + 1.05 * fract(seed * 7.31);
        float hot = 0.0;
        vec3 v;

        if (role > 3.5 || (role > 0.5 && role < 1.5)) {
          // Anything that lives on a link
          float len = length(aEvEnd);
          vec3 dir = aEvEnd / len;
          vec3 n1 = normalize(cross(dir, vec3(0.13, 1.0, 0.21)));
          vec3 n2 = cross(dir, n1);
          float u;
          if (role > 3.5) {
            u = 1.0 - fract(ph + uT * aEv.z) + spread * 0.0105;
            float taper = 1.0 - spread / 11.0;
            a *= taper * taper * (0.55 + 0.9 * emph) * smoothstep(0.0, 0.10, u) * (1.0 - smoothstep(0.90, 1.0, u));
            px = 1.7 + 2.1 * taper;
            hot = taper * 0.65;
            spread = 0.12;
          } else {
            u = fract(ph + uT * aEv.z);
            // light carried by the pulse as it passes
            float back = u - (1.0 - fract(uT * 0.17 + aEv.x * 0.21));
            float wave = back > 0.0 ? exp(-back * 7.0) : exp(back * 45.0);
            a *= 0.80 + wave * (0.45 + 0.9 * emph);
            hot = wave * (0.14 + 0.24 * emph);
          }
          float sw = seed * 6.2831853 + uT * 0.35;
          float wd = 5.6 + 7.0 * exp(-u * 9.0) + 8.0 * exp(-(1.0 - u) * 11.0);
          float bow = sin(u * 3.14159265) * sin(uT * 0.31 + aEv.x * 1.9) * 5.0;
          v = dir * (u * len) + (n1 * cos(sw) + n2 * sin(sw)) * spread * wd + n1 * bow;
        } else if (role > 2.5) {
          v = raw + vec3(sin(uT * 0.11 + seed * 31.0), cos(uT * 0.09 + ph * 27.0), sin(uT * 0.07 + seed * 19.0)) * 9.0;
          px = 1.4;
        } else if (role > 1.5) {
          v = vec3(0.0);
        } else {
          // Clusters: slow spin of their own, a slight breath, and wandering points
          vec3 c = rotY(raw * (1.0 + 0.03 * sin(uT * 0.5 + aEv.x * 1.7) + 0.07 * emph), uT * aEv.z);
          c += vec3(sin(uT * 0.42 + seed * 37.0), cos(uT * 0.37 + seed * 51.0), sin(uT * 0.31 + seed * 29.0)) * 1.8;
          v = aEvEnd + c;
        }

        v = rotX(rotY(v, uEvView.x), uEvView.y);
        float es = 1000.0 / (1000.0 - v.z);
        vec2 flat2 = v.xy * es;
        if (role > 1.5 && role < 2.5) {
          float an = ph * 6.2831853 + uT * aEv.z;
          flat2 = vec2(cos(an), sin(an)) * spread;       // hub ring always faces the viewer
        }
        // keep the hub caption clear
        a *= 1.0 - 0.72 * (1.0 - smoothstep(34.0, 54.0, abs(flat2.x))) * (1.0 - smoothstep(12.0, 22.0, abs(flat2.y)));

        float nearness = clamp(v.z / 470.0 + 0.5, 0.0, 1.0);
        a *= mix(0.40, 1.0, nearness);
        float small = clamp((uEvScale - 0.36) / 0.5, 0.0, 1.0);
        evPx = px * mix(0.74, 1.34, nearness) * mix(0.82, 1.0, small) * (1.0 + 0.12 * emph);

        float k = aEvRand.z;
        evCol = k > 3.5 ? vec3(0.78, 0.30, 0.13)
          : k > 2.5 ? mix(vec3(0.86, 0.58, 0.24), vec3(0.98, 0.76, 0.42), seed)
          : k > 1.5 ? mix(vec3(0.80, 0.76, 0.71), vec3(1.0, 0.95, 0.88), seed)
          : k > 0.5 ? mix(vec3(0.97, 0.58, 0.22), vec3(1.0, 0.72, 0.38), seed)
          : mix(vec3(0.97, 0.31, 0.12), vec3(1.0, 0.43, 0.19), seed);
        evCol = mix(evCol, vec3(1.0, 0.90, 0.76), clamp(hot, 0.0, 0.8));
        evA = a;

        // Position is already projected, so it carries no depth into the shared lens below
        p = mix(p, vec3(uEvOrigin + flat2 * uEvScale, 0.0), evMix);
      }

      // Swirling arc offset during morph transition
      float arc = sin(m * 3.14159265) * uSwirl;
      vec2 rel = p.xy - mix(uCA.xy, uCB.xy, m);
      p.xy += vec2(-rel.y, rel.x) * arc * (0.18 + 0.22 * sd);
      p.xy += vec2(sin(sd * 27.3 + uT * 0.5), cos(sd * 19.7 + uT * 0.4)) * arc * 78.0;
      p.z += sin(sd * 61.0) * arc * 190.0;

      // First load: the sphere condenses out of a scattered cloud
      float it = smoothstep(0.0, 1.0, clamp(uIntro * 1.5 - sd * 0.5, 0.0, 1.0));
      vec2 ir = p.xy - uCA.xy;
      p.xy += (rot2(ir, (1.0 - it) * 0.9) * (1.0 + (1.0 - it) * (0.5 + 1.6 * fract(sd * 37.1))) - ir);
      float parScale = 1.0 - evMix;   // the graph takes parallax as a change of view angle
      p.xy += uPar * (0.45 + ly * 0.55) * parScale;

      // BinaryAI-faithful smooth cursor repulsion cavity + soft organic luminous rim
      float camD = uCam;
      float s0 = camD / max(420.0, camD - p.z);
      vec2 dm = clamp(p.xy * s0 - uMouse, -4000.0, 4000.0);
      float dl = length(dm);
      float rOut = max(20.0, uMouseRadius * 1.24);
      float inf = 0.0;
      // On the graph the cursor lights nearby points; the cavity closes completely over a node
      float push = uMouseAmt * (1.0 - evMix * (0.60 + 0.40 * uEvView.z));
      evA *= 1.0 + 0.75 * uMouseAmt * (1.0 - smoothstep(20.0, 125.0, dl));
      if (push > 0.001 && dl < rOut) {
        float u = clamp(dl / rOut, 0.0, 1.0);
        vec2 radDir = dl > 0.001 ? (dm / dl) : vec2(cos(sd * 6.283185), sin(sd * 6.283185));
        float ang = dl > 0.001 ? atan(dm.y, dm.x) : (sd * 6.283185);
        float rimOrg = 0.07 * sin(ang * 3.0 + uT * 0.85) + 0.05 * cos(ang * 5.0 - uT * 0.62) + 0.055 * sin(sd * 29.0 + uT * 0.9);
        float rIn = uMouseRadius * (0.54 + rimOrg);
        float sCurve = (1.0 - u) * (1.0 - u) * (1.0 + 0.65 * u);
        float targetR = dl + rIn * sCurve;
        float jitter = (fract(sd * 13.7 + ly * 0.37) - 0.5) * 28.0 * (1.0 - u);
        float pushDist = max(0.0, targetR + jitter - dl);
        vec2 tang = vec2(-radDir.y, radDir.x) * sin(sd * 19.3 + uT * 1.1) * 6.0 * (1.0 - u);
        float layerScale = 1.0 - ly * 0.04;
        p.xy += ((radDir * pushDist + tang) / max(0.25, s0)) * push * layerScale;
        p.z -= (1.0 - u) * (1.0 - u) * 26.0 * push;
        inf = pow(max(0.001, 1.0 - u), 1.45) * uMouseAmt;
      }

      float tw = 0.86 + 0.14 * sin(uT * (1.3 + sd * 2.0) + sd * 62.8);

      float s = camD / max(420.0, camD - p.z);
      gl_Position = vec4(p.xy * s / max(vec2(1.0), uRes * 0.5), 0.0, 1.0);

      float normR = max(120.0, uRadius);
      float zNorm = clamp((p.z / normR + 1.0) * 0.5, 0.0, 1.0);
      float rimBase = max(0.001, clamp(1.0 - abs(p.z / normR), 0.0, 1.0));
      float rim = pow(rimBase, 1.6);
      float dof = abs(p.z - normR * 0.12) / (normR * 2.2);

      // BinaryAI-calibrated fine pinpoint sizing & balanced sparkle density (~29k tiny dots, zero whiteout!)
      float szDepth = mix(0.68, 1.06, zNorm);
      float fieldPx = aR.z * szDepth * (1.0 + pulse * 0.42) * s * step(0.01, lit) * mix(uGA.x, uGB.x, m) * (1.0 - uGhost.x * 0.16);
      gl_PointSize = mix(fieldPx, evPx * step(0.004, evA), evMix) * uDPR;

      float zPow = pow(max(0.001, zNorm), 0.78);
      float depthFade = mix(0.30, 0.96, zNorm) + rim * 0.14;
      float warm = mix(uGA.y, uGB.y, m);
      vec3 fieldCol = mix(aC, aC * vec3(1.10, 0.74, 0.52), warm);
      vC = fieldCol * (mix(0.88, 1.15, zNorm) + rim * 0.06);
      vC = mix(vC, vec3(1.0, 0.66, 0.34), clamp(pulse * 0.55 + arc * 0.16, 0.0, 0.8)); // amber energy
      vC = mix(vC, evCol, evMix);
      vA = aR.w * tw * depthFade * (1.0 - dof * 0.08) * lit * (1.0 + pulse * 0.80) * mix(uGA.w, uGB.w, m);
      vA = mix(vA, min(1.0, evA * (0.88 + 0.12 * tw)), evMix)  // never past full: highlights stay orange, not white
        * it * uAlpha;
      if (uGhost.x > 0.5) vA *= uGhost.y * max(mix(uGA.z, uGB.z, m), arc * 0.8) * (1.0 - uGhost.x * 0.24);
    }
  `;

  const P_FS = `
    #ifdef GL_FRAGMENT_PRECISION_HIGH
    precision highp float;
    #else
    precision mediump float;
    #endif
    varying vec3 vC;
    varying float vA;
    varying float vEvMode;
    void main() {
      float d = length(gl_PointCoord - vec2(0.5));
      float crispA = 1.0 - smoothstep(0.18, 0.50, d);
      // Evidence graph: a solid disc with a one-pixel edge and no halo
      float evA = 1.0 - smoothstep(0.34, 0.50, d);
      float a = mix(crispA, evA, vEvMode) * vA;
      vec3 crispCol = mix(vC, vec3(1.0, 0.93, 0.84), (1.0 - smoothstep(0.0, 0.26, d)) * 0.20);
      vec3 col = mix(crispCol, vC, vEvMode);
      gl_FragColor = vec4(col * a, a);
    }
  `;

  // Dashed links between hub and documents. Same turn, tilt and lens as the particles.
  const EL_VS = `
    precision highp float;
    attribute vec3 aPos;
    attribute vec4 aMeta; // node, position along link, kind, -
    uniform vec2 uRes, uEvOrigin;
    uniform float uT, uEvScale, uAlpha;
    uniform vec3 uEvView;
    uniform float uEvNode[7];
    varying vec3 vCol;
    varying float vA;
    float nodeAmt(float i) {
      if (i < 0.5) return uEvNode[0];
      if (i < 1.5) return uEvNode[1];
      if (i < 2.5) return uEvNode[2];
      if (i < 3.5) return uEvNode[3];
      if (i < 4.5) return uEvNode[4];
      if (i < 5.5) return uEvNode[5];
      return uEvNode[6];
    }
    void main() {
      float c = cos(uEvView.x), s = sin(uEvView.x);
      vec3 v = vec3(c * aPos.x + s * aPos.z, aPos.y, -s * aPos.x + c * aPos.z);
      c = cos(uEvView.y); s = sin(uEvView.y);
      v = vec3(v.x, c * v.y - s * v.z, s * v.y + c * v.z);
      vec2 f = v.xy * 1000.0 / (1000.0 - v.z);
      gl_Position = vec4((uEvOrigin + f * uEvScale) / max(vec2(1.0), uRes * 0.5), 0.0, 1.0);

      float emph = nodeAmt(aMeta.x);
      float back = aMeta.y - (1.0 - fract(uT * 0.17 + (aMeta.x + 1.0) * 0.21));
      float wave = back > 0.0 ? exp(-back * 7.0) : exp(back * 45.0);
      vec3 base = aMeta.z > 1.5 ? vec3(0.96, 0.70, 0.34) : vec3(1.0, 0.36, 0.16);
      vCol = mix(base, vec3(1.0, 0.82, 0.60), clamp(wave * emph, 0.0, 0.8));
      float nearness = clamp(v.z / 470.0 + 0.5, 0.0, 1.0);
      vA = (0.46 + 0.50 * emph + wave * (0.10 + 0.4 * emph)) * mix(0.45, 1.0, nearness)
        * (1.0 - 0.45 * uEvView.z * (1.0 - emph)) * smoothstep(60.0, 64.0, length(f)) * uAlpha;
    }
  `;

  const EL_FS = `
    #ifdef GL_FRAGMENT_PRECISION_HIGH
    precision highp float;
    #else
    precision mediump float;
    #endif
    varying vec3 vCol;
    varying float vA;
    void main() {
      gl_FragColor = vec4(vCol * vA, vA);
    }
  `;

  const problems = [];               // what went wrong, for diagnostics.html
  const report = msg => {
    if (problems.length < 12 && !problems.includes(msg)) problems.push(msg);
    console.warn('EvidenceParticles:', msg);
  };

  function compileShader(type, src, label) {
    const s = gl.createShader(type);
    if (!s) return null;
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
      if (!gl.isContextLost()) report(`${label} shader did not compile: ${(gl.getShaderInfoLog(s) || 'no details').trim().slice(0, 300)}`);
      gl.deleteShader(s);
      return null;
    }
    return s;
  }

  // Returns { program, at } where `at` maps attribute names to fixed slots, or null
  function linkProgram(vsSrc, fsSrc, label, attrs) {
    const vs = compileShader(gl.VERTEX_SHADER, vsSrc, label + ' vertex');
    const fs = vs && compileShader(gl.FRAGMENT_SHADER, fsSrc, label + ' fragment');
    if (!vs || !fs) { if (vs) gl.deleteShader(vs); return null; }
    const program = gl.createProgram();
    gl.attachShader(program, vs);
    gl.attachShader(program, fs);
    attrs.forEach((name, i) => gl.bindAttribLocation(program, i, name));
    gl.linkProgram(program);
    gl.deleteShader(vs);
    gl.deleteShader(fs);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      if (!gl.isContextLost()) report(`${label} program did not link: ${(gl.getProgramInfoLog(program) || 'no details').trim().slice(0, 300)}`);
      gl.deleteProgram(program);
      return null;
    }
    const at = {};
    attrs.forEach(name => { at[name] = gl.getAttribLocation(program, name); });   // looked up once, not per frame
    return { program, at };
  }

  function makeBuffer(data, usage) {
    const b = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, b);
    gl.bufferData(gl.ARRAY_BUFFER, data, usage);
    return b;
  }

  let slots = 0;
  function bindProgram(prog, count) {
    gl.useProgram(prog.program);
    for (let i = count; i < slots; i++) gl.disableVertexAttribArray(i);
    slots = count;
  }
  function bindAttr(prog, name, buf, size) {
    const loc = prog.at[name];
    if (loc === undefined || loc < 0) return;
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0);
  }

  let backend = 'none';
  let ctx2d = null;
  let running = false;

  let software = false;              // WebGL is being emulated on the CPU
  let rendererName = '';

  function getGL() {
    const base = { antialias: false, alpha: true, premultipliedAlpha: true, depth: false, stencil: false };
    const tries = [['webgl', { ...base, powerPreference: 'high-performance' }], ['webgl', base], ['webgl', undefined], ['experimental-webgl', undefined]];
    for (const [type, opts] of tries) {
      try {
        const c = canvas.getContext(type, opts);
        if (c) return c;
      } catch { /* try the next form */ }
    }
    return null;
  }

  function initGL() {
    if (!window.WebGLRenderingContext) { report('This browser has no WebGL.'); return false; }
    gl = getGL();
    if (!gl) { report('WebGL is switched off or blocked, so the simpler 2D particles are used.'); return false; }
    if (gl.isContextLost()) { gl = null; report('The graphics driver dropped WebGL during start-up.'); return false; }
    if (gl.getParameter(gl.MAX_VERTEX_ATTRIBS) < 7) { report('The GPU supports too few vertex attributes.'); return false; }

    const info = gl.getExtension('WEBGL_debug_renderer_info');
    rendererName = String((info && gl.getParameter(info.UNMASKED_RENDERER_WEBGL)) || gl.getParameter(gl.RENDERER) || '');
    software = /swiftshader|llvmpipe|softpipe|software|basic render|warp/i.test(rendererName);
    slots = 0;

    pProg = linkProgram(P_VS, P_FS, 'Particle', ['aA', 'aB', 'aC', 'aR', 'aEv', 'aEvEnd', 'aEvRand']);
    if (!pProg) return false;
    evLineProg = linkProgram(EL_VS, EL_FS, 'Link', ['aPos', 'aMeta']);   // optional: the graph works without it

    const locate = (prog, into, names) => names.forEach(n => { into[n] = gl.getUniformLocation(prog.program, n); });
    locate(pProg, pLoc, ['uRes', 'uMouse', 'uPar', 'uDPR', 'uT', 'uMix', 'uYaw', 'uIntro', 'uAlpha', 'uMouseRadius', 'uMouseAmt', 'uRadius', 'uEvSide', 'uEvOrigin', 'uEvScale', 'uEvView', 'uEvNode', 'uCA', 'uCB', 'uFA', 'uFB', 'uGA', 'uGB', 'uGhost', 'uCam', 'uSwirl']);
    if (evLineProg) locate(evLineProg, elLoc, ['uRes', 'uEvOrigin', 'uT', 'uEvScale', 'uAlpha', 'uEvView', 'uEvNode']);

    bForm = [];
    for (let f = 0; f < FORMS; f++) bForm.push(gl.createBuffer());
    bpRef = makeBuffer(aRef, gl.STATIC_DRAW);
    bpCol = makeBuffer(aCol, gl.STATIC_DRAW);
    bpEv = gl.createBuffer();
    bpEvEnd = gl.createBuffer();
    bpEvRand = gl.createBuffer();
    if (evLineProg) {
      bElPos = makeBuffer(evDashArr, gl.STATIC_DRAW);
      bElMeta = makeBuffer(evDashMetaArr, gl.STATIC_DRAW);
    }

    gl.enable(gl.BLEND);
    // Soft-additive (screen) blend: overlapping particles saturate smoothly instead of clipping.
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_COLOR);
    gl.clearColor(0, 0, 0, 0);
    backend = 'webgl';
    return true;
  }

  /* A canvas that has ever produced a WebGL context can never give a 2D one, so the fallback
     always gets a new canvas element in the same place.                                     */
  function initFallback2D() {
    const fresh = canvas.cloneNode(false);
    canvas.replaceWith(fresh);
    canvas = fresh;
    gl = null;
    ok = false;
    ctx2d = canvas.getContext('2d');
    backend = ctx2d ? 'canvas2d' : 'none';
    if (!ctx2d) report('Neither WebGL nor 2D canvas is available. The page works without particles.');
    return !!ctx2d;
  }

  function disposeGL() {
    if (!gl) return;
    [...bForm, bpRef, bpCol, bpEv, bpEvEnd, bpEvRand, bElPos, bElMeta].forEach(b => b && gl.deleteBuffer(b));
    [pProg, evLineProg].forEach(p => p && gl.deleteProgram(p.program));
    bForm = [];
    bpRef = bpCol = bpEv = bpEvEnd = bpEvRand = bElPos = bElMeta = null;
    pProg = evLineProg = null;
  }

  // ---- Runtime state ----
  let flow = 0;            // smoothed position on the 0..8 formation track
  let flowTarget = 0;      // where scroll says it should be
  let flowVel = 0;         // formations per second
  let flowMark = 0;        // value at the last scroll-driven update
  let flowStamp = -1e9;    // time of the last scroll-driven update
  let ok = false;
  let vis = true;
  let rafId = null;

  const scratch = new Float32Array(N * 4);

  // Regenerate every formation for the current layout. Runs on load and (debounced) resize only.
  // Returns false if the GPU ran out of memory.
  function buildFormations() {
    if (gl && ok) { for (let i = 0; i < 8 && gl.getError() !== gl.NO_ERROR; i++); }
    for (let f = 0; f < FORMS; f++) {
      if (gl && ok) {
        fillParticles(f, scratch);
        gl.bindBuffer(gl.ARRAY_BUFFER, bForm[f]);
        gl.bufferData(gl.ARRAY_BUFFER, scratch, gl.STATIC_DRAW);
      } else if (ctx2d) {
        cpuForm[f] = cpuForm[f] || new Float32Array(N * 4);
        fillParticles(f, cpuForm[f]);
      }
    }
    if (gl && ok) {
      [[bpEv, evAttr], [bpEvEnd, evEnd], [bpEvRand, evRandAttr]].forEach(([b, d]) => {
        gl.bindBuffer(gl.ARRAY_BUFFER, b);
        gl.bufferData(gl.ARRAY_BUFFER, d, gl.STATIC_DRAW);
      });
      if (gl.getError() === gl.OUT_OF_MEMORY) return false;
    }
    return true;
  }

  function sizeCanvas() {
    const cw = Math.max(1, Math.round(W * DPR)), ch = Math.max(1, Math.round(H * DPR));
    if (canvas.width !== cw || canvas.height !== ch) {
      canvas.width = cw;
      canvas.height = ch;
    }
    if (gl && ok) gl.viewport(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight);   // may be smaller than asked for
   
  }

  let screenDPR = 0;
  // Canvas pixels per CSS pixel: the display's own ratio (which already includes Windows scaling
  // and browser zoom), limited by the profile, the canvas size and the GPU.
  function readDPR() {
    const L = LADDER[level], P = PROFILES[L.name];
    screenDPR = window.devicePixelRatio || 1;
    const floor = Math.min(1, Math.max(0.75, screenDPR));
    let d = Math.max(floor, Math.min(screenDPR, W < 720 ? Math.min(P.res, 1.75) : P.res) * L.res);
    d = Math.min(d, Math.sqrt(P.mp * 1e6 / (W * H)));
    if (gl && ok) d = Math.min(d, gl.getParameter(gl.MAX_RENDERBUFFER_SIZE) / Math.max(W, H));
    return Math.max(0.5, d);
  }

  function resize() {
    W = Math.max(1, canvas.clientWidth || window.innerWidth || 1440);
    H = Math.max(1, canvas.clientHeight || window.innerHeight || 900);
    DPR = readDPR();
    sizeCanvas();
    measureSectionAnchors();
    if (!buildFormations()) {
      report('The GPU ran out of memory, so the simpler 2D particles are used.');
      disposeGL();
      initFallback2D();
      sizeCanvas();
      buildFormations();
    }
    settle(2500);
    placeEvNodes();
  }

  // Pointer & touch tracking (delta-time smoothed; cavity closes smoothly in place on leave)
  const MOUSE_REPULSION_RADIUS = 122; // CSS px (tuned to BinaryAI reference cavity; ~100-150 range)
  let tx = 0, ty = 0, mx = 0, my = 0;
  let tpx = 0, tpy = 0, px = 0, py = 0;
  let mouseActive = false, mouseAmt = 0;

  function setPointerTarget(clientX, clientY) {
    tx = clientX - W / 2;
    ty = H / 2 - clientY;
    tpx = (clientX / W - 0.5) * 2 * 22;
    tpy = -(clientY / H - 0.5) * 2 * 14;
    if (!mouseActive && mouseAmt < 0.02) {
      mx = tx;
      my = ty;
    }
    mouseActive = true;
  }
  function clearPointerTarget() {
    mouseActive = false;
    tpx = 0;
    tpy = 0;
  }
  const onPointerMove = e => {
    if (e.pointerType === 'touch') return;
    setPointerTarget(e.clientX, e.clientY);
  };
  const onPointerLeave = () => clearPointerTarget();
  const onPointerOut = e => {
    if (!e.relatedTarget) clearPointerTarget();
  };
  const onTouchStart = e => {
    if (e.touches && e.touches.length > 0) {
      setPointerTarget(e.touches[0].clientX, e.touches[0].clientY);
    }
  };
  const onTouchMove = e => {
    if (e.touches && e.touches.length > 0) {
      setPointerTarget(e.touches[0].clientX, e.touches[0].clientY);
    }
  };
  const onTouchEnd = () => clearPointerTarget();
  window.addEventListener('pointermove', onPointerMove, { passive: true });
  document.documentElement.addEventListener('pointerleave', onPointerLeave, { passive: true });
  document.addEventListener('pointerout', onPointerOut, { passive: true });
  window.addEventListener('pointercancel', onPointerLeave, { passive: true });
  window.addEventListener('blur', onPointerLeave, { passive: true });
  window.addEventListener('touchstart', onTouchStart, { passive: true });
  window.addEventListener('touchmove', onTouchMove, { passive: true });
  window.addEventListener('touchend', onTouchEnd, { passive: true });
  window.addEventListener('touchcancel', onTouchEnd, { passive: true });

  // Frame-loop state
  let lastT = performance.now();
  let T = 0, yaw = 0, intro = CALM ? 1 : 0, introOn = CALM;
  let evHoverIdx = -1, evActiveIdx = 0;
  const evNode = new Float32Array(EV_NODES.length);   // eased emphasis per document
  let evSpin = 0.42, evPace = 1, evTurn = 0.42, evTilt = 0.1, evDim = 0;
  /* Governor. Watches real frame times and moves along LADDER in both directions.
     - One slow moment does nothing: it takes three slow windows in a row to step down.
     - Every step down has to earn its place. If frames do not get faster, the limit was not the
       GPU (a 30 fps battery-saver cap, for example), so the quality is put back.
     - After a steady good spell it tries the next level up, waiting longer after each failure. */
  const WINDOW_MS = 1400;
  let samples = [], windowMs = 0, quietUntil = 0;
  let slowRuns = 0, fastRuns = 0, retryAfter = 6;
  let capMs = 0;                     // frame time this browser is limited to, once recognised
  let trial = null;                  // { from, ms, misses } while a step down is being judged
  let climb = null;                  // level we came from while a step up is being judged
  let lastMs = 0;

  const settle = ms => { quietUntil = performance.now() + ms; samples = []; windowMs = 0; };

  function setLevel(l) {
    level = Math.max(0, Math.min(LADDER.length - 1, l));
    DPR = readDPR();
    sizeCanvas();
    slowRuns = fastRuns = 0;
    settle(700);
  }

  function governor(rawDt, now) {
    if (locked || now < quietUntil || rawDt > 400 || rawDt <= 0) return;
    samples.push(rawDt);
    windowMs += rawDt;
    if (windowMs < WINDOW_MS || samples.length < 4) return;
    samples.sort((a, b) => a - b);
    const ms = lastMs = samples[samples.length >> 1];       // median: immune to single hitches
    samples = []; windowMs = 0;
    if (ms < capMs * 0.8) capMs = 0;                        // the cap has been lifted
    const slowAt = Math.max(25, capMs * 1.3), fastAt = Math.max(19, capMs * 1.12);

    if (trial) {
      if (ms < trial.ms * 0.88) {                           // it helped: keep it
        trial = null;
      } else if (++trial.misses >= 2) {                     // two steps, no gain: not the GPU
        capMs = Math.min(trial.ms, ms);
        const back = trial.from;
        trial = null;
        setLevel(back);
        return;
      }
    }
    if (ms > slowAt) {
      fastRuns = 0;
      if (climb !== null) {                                 // the step up was too much
        const back = climb;
        climb = null;
        retryAfter = Math.min(60, retryAfter * 2);
        setLevel(back);
      } else if (++slowRuns >= (trial ? 1 : 3) && level < LADDER.length - 1) {
        if (!trial) trial = { from: level, ms, misses: 0 };
        setLevel(level + 1);
      }
    } else {
      slowRuns = 0;
      if (ms <= fastAt) fastRuns++; else fastRuns = 0;
      if (climb !== null && fastRuns >= 2) climb = null;    // the step up holds
      if (level > 0 && climb === null && fastRuns >= retryAfter) {
        climb = level;
        setLevel(level - 1);
      }
    }
  }

  const lerp = (a, b, t) => a + (b - a) * t;

  function stepState(now, dt) {
    const dts = dt / 1000;
    T += dts * PACE;

    // While scrolling, follow the scroll exactly (either direction). Once it rests, finish
    // the nearest formation so the page never sits on a half-formed cloud.
    const tgt = now - flowStamp > 260 ? Math.round(flowTarget) : flowTarget;
    // Ease the population to the profile's size, so a quality change is never visible as a jump
    const want = wantN();
    if (drawN !== want) {
      const move = Math.max(40, Math.abs(want - drawN) * Math.min(1, dts * 2.2));
      drawN = Math.abs(want - drawN) <= move ? want : Math.round(drawN + Math.sign(want - drawN) * move);
    }

    if (CALM) {
      // Calm: one slow, direct blend to the nearest shape, no scrubbing, no spring
      const to = Math.round(flowTarget);
      if (Math.abs(to - flow) > 1) flow = to - Math.sign(to - flow);
      flow += Math.max(-dts * 0.9, Math.min(dts * 0.9, to - flow));
      flowVel = 0;
    }     else {
      // Critically damped spring: speed is continuous, so a morph eases in as well as out, and
      // reversing the scroll mid-morph turns the particles round instead of snapping them.
      const w = 7.2, cap = 3.8, sub = Math.ceil(dts / 0.017), h = dts / sub;
      for (let i = 0; i < sub; i++) {
        flowVel += (w * w * (tgt - flow) - 2 * w * flowVel) * h;
        flowVel = Math.max(-cap, Math.min(cap, flowVel));
        flow += flowVel * h;
      }
      flow = clampForm(flow);
      if (Math.abs(tgt - flow) < 0.0015 && Math.abs(flowVel) < 0.02) { flow = tgt; flowVel = 0; }
    }

    const k = r => 1 - Math.exp(-dts * r);
    if (introOn && intro < 1) intro = Math.min(1, intro + dts / 2.1);

    // Evidence graph: constant turn that eases down while a document is under the cursor, so it
    // can be read and clicked, and eases back afterwards. Nothing is ever reset.
    evPace += ((evHoverIdx >= 0 ? 0.12 : 1) - evPace) * k(3);
    evSpin = (evSpin + dts * EV_TURN * evPace * PACE) % (2 * Math.PI);
    for (let i = 0; i < evNode.length; i++) {
      const to = i === evHoverIdx ? 1 : i === evActiveIdx ? (evHoverIdx >= 0 ? 0.18 : 0.34) : 0;
      evNode[i] += (to - evNode[i]) * k(to > evNode[i] ? 8 : 4.5);
    }
    evDim += ((evHoverIdx >= 0 ? 1 : 0) - evDim) * k(5);
    const scrollProg = CALM ? 0 : window.scrollY / Math.max(1, document.documentElement.scrollHeight - H);
    yaw += (scrollProg * 2.8 - yaw) * k(3);

    if (mouseActive) {
      mx += (tx - mx) * k(18);
      my += (ty - my) * k(18);
    }
    mouseAmt += ((mouseActive ? 1 : 0) - mouseAmt) * k(mouseActive ? 11 : 4.2);
    if (!mouseActive && mouseAmt < 0.001) mouseAmt = 0;
    px += (tpx - px) * k(4.5);
    py += (tpy - py) * k(4.5);
    aimEvidence();
  }

  function aimEvidence() {
    evTurn = evSpin + px * 0.006;
    evTilt = 0.10 + Math.sin(T * 0.21) * 0.035 - py * 0.005;
  }

  // Move the SVG anchors and labels with the same transform the vertex shader uses
  const evPos = [...document.querySelectorAll('[data-ev-pos]')];
  function placeEvNodes() {
    const c = Math.cos(evTurn), s = Math.sin(evTurn), ct = Math.cos(evTilt), st = Math.sin(evTilt);
    const at = evPos.map(g => {
      const n = EV_NODES[g.dataset.evPos];
      const x = c * n.x + s * n.z, z0 = -s * n.x + c * n.z;
      const y = ct * n.y - st * z0, z = st * n.y + ct * z0;
      const e = EV_LENS / (EV_LENS - z), near = Math.max(0, Math.min(1, z / 470 + 0.5));
      const X = EV_HUB_CX + x * e, Y = EV_HUB_CY - y * e, sc = 1 + (e - 1) * 0.7;
      g.setAttribute('transform', `translate(${X.toFixed(2)} ${Y.toFixed(2)}) scale(${sc.toFixed(3)})`);
      g.style.opacity = (0.70 + 0.30 * Math.max(near, evNode[g.dataset.evPos])).toFixed(3);
      return { g, X, L: Y + (n.y > 0 ? -39 : 49) * sc, z: z + 1000 * evNode[g.dataset.evPos], show: 1 };
    });
    // When two labels pass each other the farther one bows out, smoothly, and comes back
    const ramp = (d, far, close) => Math.max(0, Math.min(1, (far - Math.abs(d)) / (far - close)));
    const reach = W < 560 ? 1.9 : W < 1180 ? 1.25 : 1;
    for (let i = 0; i < at.length; i++) {
      for (let j = i + 1; j < at.length; j++) {
        const k = ramp(at[i].X - at[j].X, 168 * reach, 128 * reach) * ramp(at[i].L - at[j].L, 46, 30);
        const far = at[i].z < at[j].z ? at[i] : at[j];
        far.show = Math.min(far.show, 1 - k);
      }
    }
    at.forEach(a => a.g.style.setProperty('--label', a.show.toFixed(3)));
  }

  function setEvUniforms(loc, alpha) {
    gl.uniform2f(loc.uRes, W, H);
    gl.uniform2f(loc.uPar, px, py);
    gl.uniform2f(loc.uEvOrigin, evBox.cx, evBox.cy);
    gl.uniform1f(loc.uT, T);
    gl.uniform1f(loc.uEvScale, evBox.scale || 1);
    gl.uniform1f(loc.uAlpha, alpha);
    gl.uniform3f(loc.uEvView, evTurn, evTilt, evDim);
    gl.uniform1fv(loc.uEvNode, evNode);
  }

  function draw() {
    const iA = Math.max(0, Math.min(FORMS - 1, Math.floor(flow)));
    const iB = Math.min(FORMS - 1, iA + 1);
    const mix = iA === iB ? 0 : flow - iA;

    // Keep SVG-anchored formations locked to their diagrams through scroll and parallax
    const evSide = iA === 5 ? 1 : iB === 5 ? 2 : 0;
    if (evSide) {
      measureEvAnchor();
      placeEvNodes();
    }
    if (liveAnchorDirty && (iA === 3 || iB === 3)) {
      measureSectionAnchors();
      liveAnchorDirty = false;
    }

    const A = getParams(iA), B = getParams(iB);
    const alpha = lerp(A.vis, B.vis, mix); // evidence guides and the 2D fallback; points blend per particle
    const effMouseR = W < 640 ? MOUSE_REPULSION_RADIUS * 0.72 : MOUSE_REPULSION_RADIUS;

    if (glowEl) {
      const gR = lerp(A.R, B.R, mix);
      glowEl.style.opacity = (lerp(A.gl, B.gl, mix) * intro).toFixed(3);
      glowEl.style.transform = `translate3d(${(W / 2 + lerp(A.cx, B.cx, mix)).toFixed(1)}px, ${(H / 2 - lerp(A.cy, B.cy, mix)).toFixed(1)}px, 0) scale(${(gR / 200).toFixed(3)})`;
    }

    if (gl && ok) {
      gl.clear(gl.COLOR_BUFFER_BIT);

      // Evidence guides: dashed spokes and short meteor trails, behind the particles
      const evAmt = evSide === 1 ? 1 - mix : evSide === 2 ? mix : 0;
      const evGuide = alpha * Math.max(0, evAmt * 1.6 - 0.6);
      if (evGuide > 0.01) {
        if (evLineProg) {
          bindProgram(evLineProg, 2);
          bindAttr(evLineProg, 'aPos', bElPos, 3);
          bindAttr(evLineProg, 'aMeta', bElMeta, 4);
          setEvUniforms(elLoc, evGuide);
          gl.drawArrays(gl.LINES, 0, EV_DASH_COUNT);
        }
      }

      bindProgram(pProg, 7);
      bindAttr(pProg, 'aA', bForm[iA], 4);
      bindAttr(pProg, 'aB', bForm[iB], 4);
      bindAttr(pProg, 'aR', bpRef, 4);
      bindAttr(pProg, 'aC', bpCol, 3);
      bindAttr(pProg, 'aEv', bpEv, 4);
      bindAttr(pProg, 'aEvEnd', bpEvEnd, 3);
      bindAttr(pProg, 'aEvRand', bpEvRand, 4);
      setEvUniforms(pLoc, 1);
      gl.uniform2f(pLoc.uMouse, mx, my);
      gl.uniform1f(pLoc.uDPR, DPR);
      gl.uniform1f(pLoc.uMix, mix);
      gl.uniform1f(pLoc.uYaw, yaw);
      gl.uniform1f(pLoc.uIntro, intro);
      gl.uniform1f(pLoc.uMouseRadius, effMouseR);
      gl.uniform1f(pLoc.uMouseAmt, mouseAmt);
      gl.uniform1f(pLoc.uEvSide, evSide);
      gl.uniform1f(pLoc.uRadius, lerp(A.R, B.R, mix));
      gl.uniform4f(pLoc.uCA, A.cx, A.cy, A.rs, A.fl);
      gl.uniform4f(pLoc.uCB, B.cx, B.cy, B.rs, B.fl);
      gl.uniform4f(pLoc.uFA, A.R, litShare(A.dn), A.pa, A.pk);
      gl.uniform4f(pLoc.uFB, B.R, litShare(B.dn), B.pa, B.pk);
      const hA = holdUp(A.dn), hB = holdUp(B.dn);
      gl.uniform4f(pLoc.uGA, A.sz * hA, A.wm, A.tr, A.vis * hA);
      gl.uniform4f(pLoc.uGB, B.sz * hB, B.wm, B.tr, B.vis * hB);
      gl.uniform1f(pLoc.uCam, Math.max(1050, H * 1.7));
      gl.uniform1f(pLoc.uSwirl, CALM ? 0.12 : 1);

      // Trails: the same particles drawn again, a few hundredths of a second in the past.
      // They follow the true path of every particle, through rotation and morphs alike.
      const trail = Math.max(lerp(A.tr, B.tr, mix), Math.min(1, Math.abs(flowVel)) * Math.sin(mix * Math.PI));
      const echoes = CALM ? 0 : W < 1024 ? Math.min(1, PROFILES[LADDER[level].name].echoes) : PROFILES[LADDER[level].name].echoes;
      if (echoes && trail > 0.03) {
        for (let g = echoes; g >= 1; g--) {
          const lag = g * 0.062;
          gl.uniform1f(pLoc.uT, T - lag);
          gl.uniform1f(pLoc.uMix, Math.max(0, Math.min(1, mix - flowVel * lag)));
          gl.uniform2f(pLoc.uGhost, g, 0.50);
          gl.drawArrays(gl.POINTS, 0, Math.floor(drawN * 0.7));
        }
        gl.uniform1f(pLoc.uT, T);
        gl.uniform1f(pLoc.uMix, mix);
      }
      gl.uniform2f(pLoc.uGhost, 0, 1);
      gl.drawArrays(gl.POINTS, 0, drawN);
    } else if (ctx2d) {
      draw2D(iA, iB, mix, A, B, alpha);
    }
  }

  // Canvas 2D fallback: ~3,000 of the same particles, same formations, simplified motion
  const tmpP = [0, 0, 0];
  function cpuPlace(f, i, P) {
    const a = cpuForm[f];
    let x = a[i * 4], y = a[i * 4 + 1], z = a[i * 4 + 2];
    const w = a[i * 4 + 3];
    if (P.fl === M_EMBER) {
      let yy = y + 0.5 + T * P.rs * (0.45 + 1.1 * aRef[i * 4]);
      yy -= Math.floor(yy);
      x *= W * 1.2; y = (yy - 0.5) * H * 1.25; z *= 760;
    } else if (P.fl === M_RIBBON) {
      let s = x + 0.5 + T * 0.011;
      s -= Math.floor(s) + 0.5;
      const th = s * 6.4 + T * 0.26, wd = P.R * (0.55 + 0.45 * Math.cos(s * 6.2831853)), v = y;
      x = s * W * 1.3;
      y = Math.sin(s * 6.6 + 0.5 + Math.sin(T * 0.18) * 0.35) * H * 0.27 + s * H * 0.22 + Math.cos(th) * v * wd + z;
      z = Math.sin(th) * v * wd * 1.5;
    } else if (f === 5) {
      // graph: same network, same turn
      const role = evAttr[i * 4 + 1], e = i * 3, nx = evEnd[e], ny = evEnd[e + 1], nz = evEnd[e + 2];
      if (role === EV_LINK || role === EV_PULSE) {
        const u = role === EV_LINK ? aRef[i * 4] : 1 - (evAttr[i * 4 + 3] + T * evAttr[i * 4 + 2]) % 1;
        x = nx * u; y = ny * u; z = nz * u;
      } else { x += nx; y += ny; z += nz; }
      const c = Math.cos(evTurn), s = Math.sin(evTurn), xr = c * x + s * z;
      z = -s * x + c * z; x = xr;
      const sc = (evBox.scale || 1) * EV_LENS / (EV_LENS - z);
      x *= sc; y *= sc; z = evRandAttr[i * 4 + 3] > 0 ? 0 : -1e5;
    } else {
      if (P.fl === M_PLANET && w >= 0) {
        const id = Math.floor(w), tlt = [0.62, 0.16, 1.22][id], tz = [-0.42, 0.3, 0.86][id];
        const y1 = Math.cos(tlt) * y; z += Math.sin(tlt) * y;
        const x1 = Math.cos(tz) * x - Math.sin(tz) * y1;
        y = Math.sin(tz) * x + Math.cos(tz) * y1; x = x1;
      }
      const r = P.fl === M_SLAB || P.fl === M_PLANET ? Math.sin(T * 0.2) * 0.45 : T * P.rs + yaw;
      const c = Math.cos(r), s = Math.sin(r), x2 = c * x + s * z;
      z = -s * x + c * z; x = x2;
    }
    tmpP[0] = x + P.cx; tmpP[1] = y + P.cy; tmpP[2] = z;
    return tmpP;
  }

  function draw2D(iA, iB, mix, A, B, alpha) {
    ctx2d.clearRect(0, 0, canvas.width, canvas.height);
    // The first particles in the list include the whole evidence graph
    const many = Math.min(N, 6400), stride = 2;
    const normR = Math.max(120, lerp(A.R, B.R, mix)), camZ = Math.max(1050, H * 1.7);
    for (let i = 0; i < many; i += stride) {
      const sd = aRef[i * 4];
      let m = Math.max(0, Math.min(1, mix * 1.65 - sd * 0.65));
      m = m * m * (3 - 2 * m);
      const a = cpuPlace(iA, i, A), ax = a[0], ay = a[1], az = a[2];
      const b = cpuPlace(iB, i, B);
      const x = lerp(ax, b[0], m), y = lerp(ay, b[1], m), z = lerp(az, b[2], m);
      const s = camZ / Math.max(420, camZ - z);
      const zn = Math.max(0, Math.min(1, (z / normR + 1) * 0.5));
      const r = Math.max(0.8, aRef[i * 4 + 2] * s * DPR * 0.7);
      ctx2d.globalAlpha = Math.min(1, aRef[i * 4 + 3] * (0.28 + 0.72 * zn) * alpha);
      ctx2d.fillStyle = `rgb(${aCol[i * 3] * 255 | 0},${aCol[i * 3 + 1] * 255 | 0},${aCol[i * 3 + 2] * 255 | 0})`;
      ctx2d.fillRect((W * 0.5 + (x + px) * s) * DPR, (H * 0.5 - (y + py) * s) * DPR, r, r);
    }
    ctx2d.globalAlpha = 1;
  }

  let disposed = false, drawErrors = 0;

  // The only animation loop. wake() is the only way to start it, and it refuses to start a second.
  function loop(now) {
    rafId = null;
    if (disposed || !vis || (!ok && !ctx2d)) {
      running = false;
      return;
    }
    // Display scaling can change without a resize event: dragging the window to another monitor
    if (!resizeTimer && (window.devicePixelRatio || 1) !== screenDPR) onResize();
    const raw = Math.max(0, now - lastT);
    lastT = now;
    stepState(now, Math.min(raw, 50));
    governor(raw, now);
    try {
      draw();
      drawErrors = 0;
    } catch (e) {
      report('Drawing failed: ' + (e && e.message));
      if (++drawErrors > 3) { running = false; toFallback(); return; }
    }
    rafId = window.requestAnimationFrame(loop);
  }

  function stop() {
    if (rafId) cancelAnimationFrame(rafId);
    rafId = null;
    running = false;
  }

  function toFallback() {
    if (disposed) return;
    stop();
    initFallback2D();
    if (ctx2d) { resize(); wake(); }
  }

  let resizeTimer = null;
  const onResize = () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      resizeTimer = null;
      if (disposed) return;
      // Mobile URL bars fire resize on every scroll; the canvas box (100lvh) has not changed.
      const same = canvas.clientWidth === W && canvas.clientHeight === H && screenDPR === (window.devicePixelRatio || 1);
      if (same) { measureSectionAnchors(); return; }
      resize();
    }, 150);
  };
  window.addEventListener('resize', onResize);

  let lostTimer = null, losses = 0;
  function watchContext() {
    canvas.addEventListener('webglcontextlost', e => {
      e.preventDefault();                    // without this the browser never offers it back
      if (disposed || ctx2d) return;
      ok = false;
      losses++;
      stop();
      report('The graphics driver reset. Waiting for it to come back.');
      clearTimeout(lostTimer);
      lostTimer = setTimeout(() => { if (!ok) toFallback(); }, losses > 3 ? 0 : 4000);
    });
    canvas.addEventListener('webglcontextrestored', () => {
      if (disposed || ctx2d) return;
      clearTimeout(lostTimer);
      ok = initGL();
      if (ok) { resize(); wake(); } else toFallback();
    });
  }

  function wake() {
    if (disposed || running || !vis || (!ok && !ctx2d)) return;
    lastT = performance.now();
    settle(1200);                            // frames right after waking say nothing about speed
    running = true;
    rafId = requestAnimationFrame(loop);
  }

  const onVisibility = () => {
    vis = !document.hidden;
    if (vis) wake();
  };
  document.addEventListener('visibilitychange', onVisibility);
  window.addEventListener('pageshow', onVisibility);

  const clampForm = f => Math.max(0, Math.min(FORMS - 1, f));

  // Public API for initLanding.js and visual QA
  const api = {
    // Continuous, scroll-driven position on the formation track (e.g. 3.4 = 40% from block to helix)
    setProgress(f) {
      if (!Number.isFinite(f)) return;
      f = clampForm(f);
      flowTarget = f;
      const now = performance.now();
      // A settled formation only reopens for real scrolling, not for a layout nudge of a few pixels
      const need = now - flowStamp < 260 ? 0.0005 : 0.025;
      if (Math.abs(f - flowMark) > need) {
        flowMark = f;
        flowStamp = now;
      }
    },
    setFormation(f) {
      if (typeof f === 'number' && f >= 0 && f < FORMS) flowTarget = f;
    },
    getFormation() { return Math.round(flowTarget); },
    getFlow() { return flow; },
    // Start the opening condense animation (called when the intro veil lifts)
    reveal() { introOn = true; },
    isRunning() { return running; },
    getBackend() { return backend; },
    getParticleCount() { return drawN; },
    getProfile() { return LADDER[level].name; },
    // Everything diagnostics.html shows. Nothing here identifies a person or a machine.
    getDiagnostics() {
      return {
        backend, running, profile: LADDER[level].name, level, locked, particles: drawN, population: N,
        motion: CALM ? 'calm' : 'full', renderer: rendererName, software,
        devicePixelRatio: window.devicePixelRatio || 1, canvasRatio: +DPR.toFixed(3),
        canvas: [canvas.width, canvas.height], viewport: [W, H],
        frameMs: +lastMs.toFixed(1), frameCapMs: +capMs.toFixed(1), contextLosses: losses, problems: [...problems]
      };
    },
    getEvidenceState() {
      return {
        curForm: Math.round(flow), targetForm: Math.round(flowTarget),
        activeIdx: evActiveIdx, hoverIdx: evHoverIdx, emphasis: [...evNode], turn: evTurn, evBox, dpr: DPR,
        mouseActive, mouseAmt, mouseX: mx, mouseY: my,
        mouseRadius: W < 640 ? MOUSE_REPULSION_RADIUS * 0.72 : MOUSE_REPULSION_RADIUS
      };
    },
    // Render one exact frame without the clock: used for visual QA
    renderAt(f, seconds = 0) {
      stop();
      drawN = wantN();
      flow = flowTarget = clampForm(f);
      flowVel = 0;
      T = seconds; intro = 1; liveAnchorDirty = true;
      evSpin = 0.42 + seconds * EV_TURN;
      aimEvidence();
      draw();
    },
    resume() { wake(); },
    setEvidenceHover(idx) {
      evHoverIdx = typeof idx === 'number' && idx >= 0 && idx < EV_NODES.length ? idx : -1;
    },
    setEvidenceActive(idx) {
      evActiveIdx = typeof idx === 'number' && idx >= 0 && idx < EV_NODES.length ? idx : -1;
     
    },
    dispose() {
      disposed = true;
      stop();
      clearTimeout(resizeTimer);
      clearTimeout(lostTimer);
      window.removeEventListener('pageshow', onVisibility);
      window.removeEventListener('pointermove', onPointerMove);
      document.documentElement.removeEventListener('pointerleave', onPointerLeave);
      document.removeEventListener('pointerout', onPointerOut);
      window.removeEventListener('pointercancel', onPointerLeave);
      window.removeEventListener('blur', onPointerLeave);
      window.removeEventListener('touchstart', onTouchStart);
      window.removeEventListener('touchmove', onTouchMove);
      window.removeEventListener('touchend', onTouchEnd);
      window.removeEventListener('touchcancel', onTouchEnd);
      window.removeEventListener('scroll', onScrollSync);
      window.removeEventListener('resize', onResize);
      window.removeEventListener('load', onResize);
      document.removeEventListener('visibilitychange', onVisibility);
      disposeGL();
      // Browsers allow only a handful of live WebGL contexts, so hand this one back immediately
      if (gl) gl.getExtension('WEBGL_lose_context')?.loseContext();
      gl = null;
      ctx2d = null;
      backend = 'none';
    }
  };

  try {
    ok = initGL();
  } catch (e) {
    ok = false;
    report('WebGL start-up failed: ' + (e && e.message));
  }
  if (!ok) initFallback2D();
  else watchContext();
  if (software && !locked) level = LADDER.length - 1;       // no GPU: begin light, climb if it copes
  drawN = wantN();
  if (ok || ctx2d) {
    resize();
    if (document.readyState !== 'complete') window.addEventListener('load', onResize, { once: true });
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => { if (!disposed) { measureSectionAnchors(); } });
    wake();
  }

  return api;
}
