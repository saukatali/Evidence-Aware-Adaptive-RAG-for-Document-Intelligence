import { motion } from 'motion/react';
import { useSceneCapability } from '../../utils/useSceneCapability';

/**
 * Smooth entrance wrapper for route pages.
 */
export default function PageTransition({ children, className = '' }) {
  const { reducedMotion } = useSceneCapability();

  if (reducedMotion) {
    return <div className={className}>{children}</div>;
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

