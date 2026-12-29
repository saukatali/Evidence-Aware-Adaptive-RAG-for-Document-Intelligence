import EvidenceAIIcon from './EvidenceAIIcon';
import './EvidenceAILogo.css';

const SIZE_MAP = {
  sm: { icon: 36, wordmark: 23, tagline: 7.5 },
  md: { icon: 44, wordmark: 27.5, tagline: 8.5 },
  lg: { icon: 76, wordmark: 46, tagline: 9.5 },
  xl: { icon: 120, wordmark: 72, tagline: 11.5 },
};

/**
 * Reusable EvidenceAI brand logo supporting:
 *   - variant="full"   (Variation A: particle emblem + EvidenceAI wordmark + tagline)
 *   - variant="navbar" (Variation C: compact particle emblem + EvidenceAI wordmark, no tagline)
 *   - variant="icon"   (Variation B: icon-only emblem)
 */
export default function EvidenceAILogo({
  variant = 'navbar',
  size = 'md',
  collapsed = false,
  showWordmark,
  showTagline,
  animated = false,
  cinematic = false,
  className = '',
}) {
  const dims = SIZE_MAP[size] || SIZE_MAP.md;
  const displayWordmark =
    showWordmark !== undefined ? showWordmark : variant !== 'icon' && !collapsed;
  const displayTagline =
    showTagline !== undefined ? showTagline : variant === 'full' && displayWordmark;

  const rootClasses = [
    'ev-logo-root',
    `ev-logo-root--${size}`,
    animated ? 'ev-logo-root--animated' : 'ev-logo-root--navbar',
    className,
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <span
      className={rootClasses}
      style={{
        '--ev-wordmark-size': `${dims.wordmark}px`,
        '--ev-tagline-size': `${dims.tagline}px`,
      }}
    >
      <EvidenceAIIcon size={dims.icon} animated={animated} cinematic={cinematic} />
      {displayWordmark && (
        <span className="ev-logo-copy">
          <span className="ev-logo-wordmark">
            <span className="ev-logo-evidence">Evidence</span>
            <em className="ev-logo-ai">AI</em>
          </span>
          {displayTagline && (
            <span className="ev-logo-tagline-row">
              <span className="ev-logo-tagline-line ev-logo-tagline-line--left" aria-hidden="true" />
              <span className="ev-logo-tagline">EVIDENCE-AWARE DOCUMENT INTELLIGENCE</span>
              <span className="ev-logo-tagline-line ev-logo-tagline-line--right" aria-hidden="true" />
            </span>
          )}
        </span>
      )}
    </span>
  );
}
