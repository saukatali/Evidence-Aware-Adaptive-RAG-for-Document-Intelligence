import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { FileCheck2, ShieldCheck, Sparkles } from 'lucide-react';
import { useSceneCapability } from '../../utils/useSceneCapability';

/**
 * Interactive 3D Hero Visualization for the EvidenceAI Dashboard.
 * Displays floating layered glass document panes, orbiting data particles,
 * holographic verification rings, and a sweeping intelligent scan beam.
 */
export default function HeroDocument3D({ className = '' }) {
  const hostRef = useRef(null);
  const pointerRef = useRef({ x: 0, y: 0 });
  const { isMobile, reducedMotion, webglSupported } = useSceneCapability();

  useEffect(() => {
    const container = hostRef.current;
    if (!container || !webglSupported || reducedMotion) return undefined;

    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: 'high-performance',
      });
    } catch {
      return undefined;
    }

    const width = Math.max(container.clientWidth, 240);
    const height = Math.max(container.clientHeight, 220);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, isMobile ? 1.25 : 1.75));
    renderer.setSize(width, height);
    renderer.setClearColor(0x000000, 0);

    const canvas = renderer.domElement;
    canvas.style.width = '100%';
    canvas.style.height = '100%';
    canvas.style.display = 'block';
    container.appendChild(canvas);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, width / height, 0.1, 60);
    camera.position.set(0, 0.25, 7.6);

    const ambient = new THREE.AmbientLight(0xbae6fd, 0.7);
    const keyLight = new THREE.DirectionalLight(0x38bdf8, 1.8);
    keyLight.position.set(4, 6, 5);
    const violetRim = new THREE.PointLight(0x8b5cf6, 14, 24);
    violetRim.position.set(-4, -2, 3);
    scene.add(ambient, keyLight, violetRim);

    const disposables = [];
    const rig = new THREE.Group();
    scene.add(rig);

    // 3 Layered floating glass document plates
    const plateGeo = new THREE.BoxGeometry(2.15, 2.85, 0.06);
    const plateEdgeGeo = new THREE.EdgesGeometry(plateGeo);
    const lineGeo = new THREE.BoxGeometry(1.42, 0.1, 0.075);
    const chipGeo = new THREE.BoxGeometry(0.45, 0.16, 0.08);
    disposables.push(plateGeo, plateEdgeGeo, lineGeo, chipGeo);

    const layers = [
      { z: -0.68, x: -0.45, y: 0.18, rotY: -0.22, rotZ: 0.08, color: 0x3b82f6, opacity: 0.26 },
      { z: 0.0, x: 0.0, y: 0.0, rotY: -0.1, rotZ: 0.0, color: 0x22d3ee, opacity: 0.42 },
      { z: 0.65, x: 0.42, y: -0.14, rotY: 0.06, rotZ: -0.05, color: 0x8b5cf6, opacity: 0.3 },
    ];

    const layerMeshes = layers.map((cfg, idx) => {
      const mat = new THREE.MeshPhysicalMaterial({
        color: 0x0b1120,
        emissive: cfg.color,
        emissiveIntensity: idx === 1 ? 0.2 : 0.12,
        transparent: true,
        opacity: cfg.opacity,
        roughness: 0.18,
        metalness: 0.15,
      });
      const edgeMat = new THREE.LineBasicMaterial({
        color: cfg.color,
        transparent: true,
        opacity: idx === 1 ? 0.85 : 0.55,
      });
      const barMat = new THREE.MeshBasicMaterial({
        color: idx === 1 ? 0x67e8f9 : 0x93c5fd,
        transparent: true,
        opacity: idx === 1 ? 0.65 : 0.35,
      });
      const badgeMat = new THREE.MeshBasicMaterial({
        color: 0x34d399,
        transparent: true,
        opacity: 0.85,
      });
      disposables.push(mat, edgeMat, barMat, badgeMat);

      const plate = new THREE.Mesh(plateGeo, mat);
      plate.add(new THREE.LineSegments(plateEdgeGeo, edgeMat));

      if (idx === 1) {
        // Header badge + content rows on main focus page
        const badge = new THREE.Mesh(chipGeo, badgeMat);
        badge.position.set(-0.55, 1.0, 0.02);
        plate.add(badge);

        const rowWidths = [0.95, 1.0, 0.82, 0.92, 0.68];
        rowWidths.forEach((w, rIdx) => {
          const row = new THREE.Mesh(lineGeo, barMat);
          row.scale.x = w;
          row.position.set(-0.7 + (1.42 * w) / 2 - 0.02, 0.52 - rIdx * 0.36, 0.02);
          plate.add(row);
        });
      }

      plate.position.set(cfg.x, cfg.y, cfg.z);
      plate.rotation.set(0.08, cfg.rotY, cfg.rotZ);
      plate.userData = { baseY: cfg.y, phase: idx * 1.4 };
      rig.add(plate);
      return plate;
    });

    // Sweeping Cyan Scan Laser Plane
    const scanGeo = new THREE.PlaneGeometry(2.65, 0.12);
    const scanMat = new THREE.MeshBasicMaterial({
      color: 0x22d3ee,
      transparent: true,
      opacity: 0.72,
      side: THREE.DoubleSide,
    });
    const scanBeam = new THREE.Mesh(scanGeo, scanMat);
    scanBeam.position.set(0, 0, 0.85);
    rig.add(scanBeam);

    const beamGlowGeo = new THREE.PlaneGeometry(2.65, 0.52);
    const beamGlowMat = new THREE.MeshBasicMaterial({
      color: 0x06b6d4,
      transparent: true,
      opacity: 0.16,
      side: THREE.DoubleSide,
    });
    const beamGlow = new THREE.Mesh(beamGlowGeo, beamGlowMat);
    scanBeam.add(beamGlow);
    disposables.push(scanGeo, scanMat, beamGlowGeo, beamGlowMat);

    // Holographic Orbital Rings around documents
    const holoGeo1 = new THREE.TorusGeometry(2.35, 0.018, 8, 96);
    const holoMat1 = new THREE.MeshBasicMaterial({
      color: 0x38bdf8,
      transparent: true,
      opacity: 0.4,
    });
    const holoRing1 = new THREE.Mesh(holoGeo1, holoMat1);
    holoRing1.rotation.set(Math.PI * 0.38, -Math.PI * 0.15, 0);
    rig.add(holoRing1);

    const holoGeo2 = new THREE.TorusGeometry(2.75, 0.014, 8, 96);
    const holoMat2 = new THREE.MeshBasicMaterial({
      color: 0x8b5cf6,
      transparent: true,
      opacity: 0.28,
    });
    const holoRing2 = new THREE.Mesh(holoGeo2, holoMat2);
    holoRing2.rotation.set(-Math.PI * 0.3, Math.PI * 0.22, 0.3);
    rig.add(holoRing2);
    disposables.push(holoGeo1, holoMat1, holoGeo2, holoMat2);

    // Orbiting data node particles (InstancedMesh)
    const sparkCount = isMobile ? 16 : 28;
    const sparkGeo = new THREE.SphereGeometry(0.042, 8, 8);
    const sparkMat = new THREE.MeshBasicMaterial({
      color: 0x67e8f9,
      transparent: true,
      opacity: 0.9,
    });
    const sparks = new THREE.InstancedMesh(sparkGeo, sparkMat, sparkCount);
    const sparkDummy = new THREE.Object3D();
    const sparkSeeds = Array.from({ length: sparkCount }, (_, i) => ({
      radius: 2.0 + (i % 4) * 0.35,
      speed: 0.35 + (i % 5) * 0.12,
      angleOffset: (i / sparkCount) * Math.PI * 2,
      yAmp: 0.9 + (i % 3) * 0.4,
    }));
    rig.add(sparks);
    disposables.push(sparkGeo, sparkMat);

    // ResizeObserver for clean container fit
    const resizeObserver = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const w = Math.max(entry.contentRect.width, 180);
        const h = Math.max(entry.contentRect.height, 180);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
        renderer.setSize(w, h);
      }
    });
    resizeObserver.observe(container);

    let rafId = null;
    let isDisposed = false;
    const clock = new THREE.Clock();

    const animate = () => {
      if (isDisposed || document.hidden) return;
      const t = clock.getElapsedTime();

      // Interactive pointer tilt + soft idle float
      const targetRotY = pointerRef.current.x * 0.35 + Math.sin(t * 0.5) * 0.14;
      const targetRotX = -pointerRef.current.y * 0.22 + Math.cos(t * 0.4) * 0.06;
      rig.rotation.y += (targetRotY - rig.rotation.y) * 0.08;
      rig.rotation.x += (targetRotX - rig.rotation.x) * 0.08;

      layerMeshes.forEach((m) => {
        m.position.y = m.userData.baseY + Math.sin(t * 1.1 + m.userData.phase) * 0.08;
      });

      // Intelligent sweeping scan laser
      scanBeam.position.y = Math.sin(t * 1.35) * 1.25;
      scanMat.opacity = 0.45 + Math.abs(Math.cos(t * 1.35)) * 0.38;

      holoRing1.rotation.z = t * 0.32;
      holoRing2.rotation.z = -t * 0.24;

      for (let i = 0; i < sparkCount; i += 1) {
        const s = sparkSeeds[i];
        const angle = t * s.speed + s.angleOffset;
        sparkDummy.position.set(
          Math.cos(angle) * s.radius,
          Math.sin(t * 0.9 + s.angleOffset) * s.yAmp,
          Math.sin(angle) * s.radius
        );
        sparkDummy.scale.setScalar(0.75 + Math.sin(t * 2.4 + i) * 0.3);
        sparkDummy.updateMatrix();
        sparks.setMatrixAt(i, sparkDummy.matrix);
      }
      sparks.instanceMatrix.needsUpdate = true;

      renderer.render(scene, camera);
      rafId = window.requestAnimationFrame(animate);
    };

    const handleVis = () => {
      if (document.hidden) {
        if (rafId !== null) {
          window.cancelAnimationFrame(rafId);
          rafId = null;
        }
        clock.stop();
      } else if (!isDisposed) {
        clock.start();
        if (rafId === null) {
          rafId = window.requestAnimationFrame(animate);
        }
      }
    };
    document.addEventListener('visibilitychange', handleVis);
    rafId = window.requestAnimationFrame(animate);

    return () => {
      isDisposed = true;
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      document.removeEventListener('visibilitychange', handleVis);
      resizeObserver.disconnect();
      disposables.forEach((d) => d.dispose());
      renderer.dispose();
      if (canvas.parentNode === container) {
        container.removeChild(canvas);
      }
    };
  }, [isMobile, reducedMotion, webglSupported]);

  const handlePointerMove = (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    pointerRef.current.x = ((e.clientX - rect.left) / Math.max(rect.width, 1) - 0.5) * 2;
    pointerRef.current.y = ((e.clientY - rect.top) / Math.max(rect.height, 1) - 0.5) * 2;
  };

  const handlePointerLeave = () => {
    pointerRef.current.x = 0;
    pointerRef.current.y = 0;
  };

  return (
    <div
      onPointerMove={handlePointerMove}
      onPointerLeave={handlePointerLeave}
      className={`relative w-full h-[260px] sm:h-[300px] lg:h-[320px] select-none ${className}`}
    >
      {/* Ambient radial glow */}
      <div
        aria-hidden="true"
        className="absolute inset-4 rounded-full bg-radial-midnight blur-2xl opacity-80 pointer-events-none"
      />

      {/* WebGL Canvas or Static Fallback */}
      {webglSupported && !reducedMotion ? (
        <div ref={hostRef} className="w-full h-full" />
      ) : (
        <div className="w-full h-full flex items-center justify-center">
          <div className="relative w-48 h-60 rounded-2xl glass-panel-elevated p-5 flex flex-col justify-between overflow-hidden">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold text-emerald-300 bg-emerald-500/15 border border-emerald-400/30 px-2 py-0.5 rounded-full">
                <ShieldCheck size={12} /> Verified
              </span>
              <Sparkles size={14} className="text-cyan-300" />
            </div>
            <div className="space-y-2.5">
              <div className="h-2 w-4/5 rounded-full bg-cyan-400/30" />
              <div className="h-2 w-full rounded-full bg-blue-400/25" />
              <div className="h-2 w-3/4 rounded-full bg-violet-400/25" />
              <div className="h-2 w-5/6 rounded-full bg-cyan-400/20" />
            </div>
            <div className="flex items-center gap-2 text-[11px] text-slate-300 font-medium">
              <FileCheck2 size={14} className="text-cyan-400" />
              <span>Evidence Corpus</span>
            </div>
          </div>
        </div>
      )}

      {/* Subtle Floating Telemetry Pill */}
      <div className="hidden sm:flex items-center gap-2 px-3 py-1.5 rounded-full glass-panel text-[11px] text-cyan-200 font-medium absolute bottom-3 left-1/2 -translate-x-1/2 pointer-events-none whitespace-nowrap">
        <span className="w-2 h-2 rounded-full bg-cyan-400 shadow-[0_0_8px_#22d3ee]" />
        <span>Live Neural Verification Matrix</span>
      </div>
    </div>
  );
}

