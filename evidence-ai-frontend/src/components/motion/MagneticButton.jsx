import { useRef, useState } from 'react';
import { motion } from 'motion/react';
import { useSceneCapability } from '../../utils/useSceneCapability';

/**
 * Interactive button with subtle magnetic pointer tracking on desktop.
 */
export default function MagneticButton({
  children,
  className = '',
  strength = 0.22,
  disabled = false,
  type = 'button',
  onClick,
  ...props
}) {
  const btnRef = useRef(null);
  const { isMobile, reducedMotion } = useSceneCapability();
  const [offset, setOffset] = useState({ x: 0, y: 0 });

  const enabled = !isMobile && !reducedMotion && !disabled;

  const handleMouseMove = (e) => {
    if (!enabled || !btnRef.current) return;
    const rect = btnRef.current.getBoundingClientRect();
    const dx = e.clientX - (rect.left + rect.width / 2);
    const dy = e.clientY - (rect.top + rect.height / 2);
    setOffset({
      x: Math.max(-7, Math.min(7, dx * strength)),
      y: Math.max(-5, Math.min(5, dy * strength)),
    });
  };

  const handleMouseLeave = () => {
    if (offset.x !== 0 || offset.y !== 0) {
      setOffset({ x: 0, y: 0 });
    }
  };

  return (
    <motion.button
      ref={btnRef}
      type={type}
      disabled={disabled}
      onClick={onClick}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      animate={{ x: offset.x, y: offset.y }}
      whileTap={enabled ? { scale: 0.97 } : undefined}
      transition={{ type: 'spring', stiffness: 320, damping: 22 }}
      className={className}
      {...props}
    >
      {children}
    </motion.button>
  );
}

