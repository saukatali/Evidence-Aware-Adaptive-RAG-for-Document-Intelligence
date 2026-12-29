import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { Network } from 'lucide-react';
import { useSceneCapability } from '../../utils/useSceneCapability';
import { useTheme } from '../../context/ThemeContext';

/**
 * Purposeful 3D WebGL Corpus & Vector Relationship Visualization.
 * Maps actual user documents and cross-document similarity edges into an interactive
 * rotating 3D node-link graph inside Obsidian Graphite / Porcelain Paper palettes.
 */
export default function CorpusTopology3D({
  documents = [],
  relationships = [],
  className = 'w-full h-[240px]',
}) {
  const hostRef = useRef(null);
  const pointerRef = useRef({ x: 0, y: 0 });
  const { isMobile, reducedMotion, webglSupported } = useSceneCapability();
  const { isDark } = useTheme();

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

    const w = Math.max(container.clientWidth, 200);
    const h = Math.max(container.clientHeight, 180);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, isMobile ? 1.25 : 1.75));
    renderer.setSize(w, h);
    renderer.setClearColor(0x000000, 0);

    const canvas = renderer.domElement;
    canvas.style.width = '100%';
    canvas.style.height = '100%';
    canvas.style.display = 'block';
    container.appendChild(canvas);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, w / h, 0.1, 50);
    camera.position.set(0, 0.2, 6.2);

    const ambient = new THREE.AmbientLight(isDark ? 0xe0e7ff : 0x334155, 0.85);
    const keyLight = new THREE.DirectionalLight(isDark ? 0x818cf8 : 0x4f46e5, 1.3);
    keyLight.position.set(4, 5, 4);
    scene.add(ambient, keyLight);

    const disposables = [];
    const graphGroup = new THREE.Group();
    scene.add(graphGroup);

    // Outer subtle wireframe bounding polyhedron
    const cageGeo = new THREE.IcosahedronGeometry(2.15, 0);
    const cageEdge = new THREE.EdgesGeometry(cageGeo);
    const cageMat = new THREE.LineBasicMaterial({
      color: isDark ? 0x6366f1 : 0x4f46e5,
      transparent: true,
      opacity: isDark ? 0.18 : 0.14,
    });
    graphGroup.add(new THREE.LineSegments(cageEdge, cageMat));
    disposables.push(cageGeo, cageEdge, cageMat);

    // Compute deterministic 3D node anchors from actual corpus documents (min 4 visual anchors)
    const nodeCount = Math.max(4, Math.min(documents.length || 6, 12));
    const nodePositions = new Map();
    const coords = [];

    const sphereGeo = new THREE.SphereGeometry(0.13, 14, 14);
    const coreMat = new THREE.MeshStandardMaterial({
      color: isDark ? 0x6366f1 : 0x4f46e5,
      roughness: 0.25,
      metalness: 0.3,
    });
    const cyanMat = new THREE.MeshStandardMaterial({
      color: isDark ? 0x22d3ee : 0x0891b2,
      roughness: 0.25,
      metalness: 0.2,
    });
    disposables.push(sphereGeo, coreMat, cyanMat);

    for (let i = 0; i < nodeCount; i += 1) {
      const phi = Math.acos(1 - (2 * (i + 0.5)) / nodeCount);
      const theta = Math.PI * (1 + Math.sqrt(5)) * (i + 0.5);
      const r = 1.45;
      const pos = new THREE.Vector3(
        r * Math.sin(phi) * Math.cos(theta),
        r * Math.cos(phi) * 0.85,
        r * Math.sin(phi) * Math.sin(theta)
      );
      const mesh = new THREE.Mesh(sphereGeo, i % 3 === 0 ? cyanMat : coreMat);
      mesh.position.copy(pos);
      graphGroup.add(mesh);
      coords.push(pos);
      const doc = documents[i];
      if (doc?.id) {
        nodePositions.set(doc.id, pos);
      }
    }

    // Build similarity edges (either real corpus relationships or structural ring fallback)
    const lineVerts = [];
    if (relationships.length > 0 && nodePositions.size >= 2) {
      relationships.slice(0, 14).forEach((rel) => {
        const a = nodePositions.get(rel.sourceId);
        const b = nodePositions.get(rel.targetId);
        if (a && b) {
          lineVerts.push(a.x, a.y, a.z, b.x, b.y, b.z);
        }
      });
    }
    if (lineVerts.length === 0) {
      for (let i = 0; i < coords.length; i += 1) {
        const next = coords[(i + 1) % coords.length];
        lineVerts.push(coords[i].x, coords[i].y, coords[i].z, next.x, next.y, next.z);
        if (i + 2 < coords.length) {
          const opp = coords[(i + 2) % coords.length];
          lineVerts.push(coords[i].x, coords[i].y, coords[i].z, opp.x, opp.y, opp.z);
        }
      }
    }

    const lineGeo = new THREE.BufferGeometry();
    lineGeo.setAttribute('position', new THREE.Float32BufferAttribute(lineVerts, 3));
    const lineMat = new THREE.LineBasicMaterial({
      color: isDark ? 0x8b5cf6 : 0x6366f1,
      transparent: true,
      opacity: isDark ? 0.42 : 0.32,
    });
    graphGroup.add(new THREE.LineSegments(lineGeo, lineMat));
    disposables.push(lineGeo, lineMat);

    const resizeObserver = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const nw = Math.max(entry.contentRect.width, 160);
        const nh = Math.max(entry.contentRect.height, 140);
        camera.aspect = nw / nh;
        camera.updateProjectionMatrix();
        renderer.setSize(nw, nh);
      }
    });
    resizeObserver.observe(container);

    let rafId = null;
    let isDisposed = false;
    const clock = new THREE.Clock();

    const animate = () => {
      if (isDisposed || document.hidden) return;
      const t = clock.getElapsedTime();
      const targetRotY = t * 0.22 + pointerRef.current.x * 0.45;
      const targetRotX = Math.sin(t * 0.35) * 0.14 - pointerRef.current.y * 0.25;
      graphGroup.rotation.y += (targetRotY - graphGroup.rotation.y) * 0.08;
      graphGroup.rotation.x += (targetRotX - graphGroup.rotation.x) * 0.08;
      renderer.render(scene, camera);
      rafId = window.requestAnimationFrame(animate);
    };

    const handleVis = () => {
      if (document.hidden) {
        if (rafId !== null) {
          window.cancelAnimationFrame(rafId);
          rafId = null;
        }
      } else if (!isDisposed && rafId === null) {
        rafId = window.requestAnimationFrame(animate);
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
  }, [documents, relationships, isMobile, reducedMotion, webglSupported, isDark]);

  if (!webglSupported || reducedMotion) {
    return (
      <div
        className={`flex flex-col items-center justify-center rounded-xl surface-muted p-6 text-center ${className}`}
      >
        <Network size={28} className="text-indigoAccent mb-2" />
        <span className="text-xs font-semibold text-ink">
          {documents.length} Corpus Nodes • {relationships.length} Links
        </span>
      </div>
    );
  }

  return (
    <div
      ref={hostRef}
      onPointerMove={(e) => {
        const rect = e.currentTarget.getBoundingClientRect();
        pointerRef.current.x = ((e.clientX - rect.left) / Math.max(rect.width, 1) - 0.5) * 2;
        pointerRef.current.y = ((e.clientY - rect.top) / Math.max(rect.height, 1) - 0.5) * 2;
      }}
      onPointerLeave={() => {
        pointerRef.current = { x: 0, y: 0 };
      }}
      className={`relative select-none ${className}`}
      aria-label="3D Corpus Vector Relationship Topology"
    />
  );
}

