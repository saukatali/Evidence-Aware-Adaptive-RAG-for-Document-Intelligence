import { useEffect } from 'react';
import { createParticleField } from '../../landing/particleField';
import { settleMotionMode } from '../../landing/motionMode';

/**
 * Shared authentication background that reuses the EXACT homepage WebGL particle-sphere engine
 * (`createParticleField` at formation 0) across Sign In, Register, Forgot Password, and OTP routes.
 *
 * Mounted once inside AuthShell so switching between authentication routes never unmounts the
 * canvas, restarts the loop, or interrupts the continuous autonomous rotation.
 */
export default function AuthParticles() {
  useEffect(() => {
    const clearMotionMode = settleMotionMode();
    const particles = createParticleField();

    if (particles) {
      particles.setFormation?.(0);
      particles.reveal?.();
    }

    return () => {
      particles?.dispose?.();
      clearMotionMode?.();
    };
  }, []);

  return (
    <>
      <div id="ambient-glow" className="auth-ambient-glow" aria-hidden="true" />
      <canvas id="bg-canvas" className="auth-canvas" aria-hidden="true" />
    </>
  );
}
