import { useEffect, useState } from 'react';
import { useSceneCapability } from '../../utils/useSceneCapability';

/**
 * Smooth cubic-out numeric counter preserving unit suffixes (e.g. "94.2%", "1.8s", or integer counts).
 */
export default function CountUpNumber({ value, duration = 900, className = '' }) {
  const { reducedMotion } = useSceneCapability();
  const strValue = String(value ?? '0');
  const match = strValue.match(/^(-?\d+(?:\.\d+)?)(.*)$/);
  const numericTarget = match ? parseFloat(match[1]) : NaN;
  const suffix = match ? match[2] : '';
  const decimalPlaces = match && match[1].includes('.') ? match[1].split('.')[1].length : 0;

  const [animatedValue, setAnimatedValue] = useState(() =>
    reducedMotion || Number.isNaN(numericTarget) ? strValue : `0${suffix}`
  );

  useEffect(() => {
    if (reducedMotion || Number.isNaN(numericTarget)) {
      return undefined;
    }

    let rafId = null;
    const startTime = performance.now();

    const tick = (now) => {
      const progress = Math.min((now - startTime) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = numericTarget * eased;
      const formatted =
        decimalPlaces > 0 ? current.toFixed(decimalPlaces) : Math.round(current).toString();
      setAnimatedValue(`${formatted}${suffix}`);
      if (progress < 1) {
        rafId = window.requestAnimationFrame(tick);
      } else {
        setAnimatedValue(strValue);
      }
    };

    rafId = window.requestAnimationFrame(tick);
    return () => {
      if (rafId !== null) window.cancelAnimationFrame(rafId);
    };
  }, [strValue, numericTarget, suffix, decimalPlaces, duration, reducedMotion]);

  const displayValue = reducedMotion || Number.isNaN(numericTarget) ? strValue : animatedValue;

  return <span className={className}>{displayValue}</span>;
}

