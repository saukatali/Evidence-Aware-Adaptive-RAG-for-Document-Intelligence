import { useState, useRef } from 'react';
import { useSceneCapability } from '../../utils/useSceneCapability';

/**
 * Restrained 3D perspective card container with subtle cursor spotlight.
 * Automatically disables tilt on mobile viewports and when reduced motion is preferred.
 */
export default function TiltCard({
  children,
  className = '',
  maxTilt = 2.8,
  onClick,
  glowColor = 'rgba(242, 79, 39, 0.06)',
  ...props
}) {
  const cardRef = useRef(null);
  const { isMobile, reducedMotion } = useSceneCapability();
  const [tilt, setTilt] = useState({ rx: 0, ry: 0, gx: 50, gy: 50, active: false });

  const interactive = !isMobile && !reducedMotion;

  const handlePointerMove = (e) => {
    if (!interactive || !cardRef.current) return;
    const rect = cardRef.current.getBoundingClientRect();
    const px = (e.clientX - rect.left) / Math.max(rect.width, 1);
    const py = (e.clientY - rect.top) / Math.max(rect.height, 1);
    setTilt({
      rx: -(py - 0.5) * 2 * maxTilt,
      ry: (px - 0.5) * 2 * maxTilt,
      gx: px * 100,
      gy: py * 100,
      active: true,
    });
  };

  const handlePointerLeave = () => {
    if (tilt.active) {
      setTilt({ rx: 0, ry: 0, gx: 50, gy: 50, active: false });
    }
  };

  return (
    <div
      ref={cardRef}
      onClick={onClick}
      onPointerMove={handlePointerMove}
      onPointerLeave={handlePointerLeave}
      style={
        interactive
          ? {
              transform: `perspective(1200px) rotateX(${tilt.rx}deg) rotateY(${tilt.ry}deg)`,
              transition: tilt.active
                ? 'transform 0.14s ease-out'
                : 'transform 0.4s cubic-bezier(0.22, 1, 0.36, 1)',
            }
          : undefined
      }
      className={`relative overflow-hidden ${className}`}
      {...props}
    >
      {interactive && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 transition-opacity duration-300"
          style={{
            opacity: tilt.active ? 1 : 0,
            background: `radial-gradient(240px circle at ${tilt.gx}% ${tilt.gy}%, ${glowColor}, transparent 72%)`,
          }}
        />
      )}
      <div className="relative z-10 h-full">{children}</div>
    </div>
  );
}
