import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { Sparkles } from 'lucide-react';
import { useSceneCapability } from '../../utils/useSceneCapability';
import { useTheme } from '../../context/ThemeContext';

/**
 * Interactive 3D geodesic neural sphere adapting to active generation state
 * and Obsidian Graphite / Porcelain Paper themes.
 */
export default function NeuralOrb3D({ active = false, className = 'w-28 h-28' }) {
  const hostRef = useRef(null);
  const activeRef = useRef(active);
  const { isMobile, reducedMotion, webglSupported } = useSceneCapability();
  const { isDark } = useTheme();

  useEffect(() => {
    activeRef.current = active;
  }, [active]);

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

    const w = Math.max(container.clientWidth, 56);
    const h = Math.max(container.clientHeight, 56);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, isMobile ? 1.25 : 1.75));
    renderer.setSize(w, h);
    renderer.setClearColor(0x000000, 0);

    const canvas = renderer.domElement;
    canvas.style.width = '100%';
    canvas.style.height = '100%';
    canvas.style.display = 'block';
    container.appendChild(canvas);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(40, w / h, 0.1, 40);
    camera.position.set(0, 0, 5.1);

    const ambient = new THREE.AmbientLight(isDark ? 0xe0e7ff : 0x334155, 0.75);
    const point = new THREE.PointLight(isDark ? 0x6366f1 : 0x4f46e5, 12, 20);
    point.position.set(3, 3, 4);
    scene.add(ambient, point);

    const disposables = [];
    const orbGroup = new THREE.Group();
    scene.add(orbGroup);

    const coreGeo = new THREE.IcosahedronGeometry(0.9, 1);
    const coreMat = new THREE.MeshStandardMaterial({
      color: isDark ? 0x4f46e5 : 0x6366f1,
      emissive: isDark ? 0x06b6d4 : 0x4f46e5,
      emissiveIntensity: isDark ? 0.35 : 0.18,
      transparent: true,
      opacity: isDark ? 0.58 : 0.72,
      roughness: 0.2,
    });
    const coreMesh = new THREE.Mesh(coreGeo, coreMat);
    orbGroup.add(coreMesh);

    const shellGeo = new THREE.IcosahedronGeometry(1.3, 1);
    const shellEdge = new THREE.EdgesGeometry(shellGeo);
    const shellMat = new THREE.LineBasicMaterial({
      color: isDark ? 0x22d3ee : 0x4f46e5,
      transparent: true,
      opacity: isDark ? 0.52 : 0.45,
    });
    const shellWire = new THREE.LineSegments(shellEdge, shellMat);
    orbGroup.add(shellWire);

    const ringGeo1 = new THREE.TorusGeometry(1.62, 0.018, 8, 72);
    const ringMat1 = new THREE.MeshBasicMaterial({
      color: isDark ? 0x6366f1 : 0x7c3aed,
      transparent: true,
      opacity: 0.48,
    });
    const ring1 = new THREE.Mesh(ringGeo1, ringMat1);
    ring1.rotation.set(Math.PI * 0.35, 0.25, 0);
    orbGroup.add(ring1);

    disposables.push(coreGeo, coreMat, shellGeo, shellEdge, shellMat, ringGeo1, ringMat1);

    const resizeObserver = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const nw = Math.max(entry.contentRect.width, 48);
        const nh = Math.max(entry.contentRect.height, 48);
        camera.aspect = nw / nh;
        camera.updateProjectionMatrix();
        renderer.setSize(nw, nh);
      }
    });
    resizeObserver.observe(container);

    let rafId = null;
    let isDisposed = false;
    let speedMultiplier = 1;
    const clock = new THREE.Clock();

    const animate = () => {
      if (isDisposed || document.hidden) return;
      const dt = Math.min(clock.getDelta(), 0.05);
      const t = clock.elapsedTime;
      const targetMult = activeRef.current ? 3.2 : 1.0;
      speedMultiplier += (targetMult - speedMultiplier) * 0.08;

      coreMesh.rotation.y += dt * 0.5 * speedMultiplier;
      coreMesh.rotation.x += dt * 0.3 * speedMultiplier;
      shellWire.rotation.y -= dt * 0.38 * speedMultiplier;
      ring1.rotation.z += dt * 0.65 * speedMultiplier;

      const pulse =
        1 + Math.sin(t * (activeRef.current ? 5.2 : 2.0)) * (activeRef.current ? 0.08 : 0.03);
      coreMesh.scale.setScalar(pulse);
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
  }, [isMobile, reducedMotion, webglSupported, isDark]);

  if (!webglSupported || reducedMotion) {
    return (
      <div className={`relative flex items-center justify-center ${className}`}>
        <div
          className={`w-3/4 h-3/4 rounded-full bg-indigo-500/15 border border-indigo-500/35 flex items-center justify-center ${active ? 'animate-pulse' : ''
            }`}
        >
          <Sparkles className="text-indigoAccent w-1/3 h-1/3" />
        </div>
      </div>
    );
  }

  return <div ref={hostRef} className={`relative ${className}`} aria-hidden="true" />;
}
