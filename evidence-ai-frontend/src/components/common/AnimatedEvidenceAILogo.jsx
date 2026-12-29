import EvidenceAILogo from './EvidenceAILogo';

/**
 * Animated EvidenceAI logo sequence reserved for loading screens and entrance reveals:
 * staggered particle appear -> document outline draw -> 3 orange lines -> orbital curve
 * -> traveling node -> Evidence reveal -> AI light sweep -> tagline fade-in -> steady ambient glow.
 */
export default function AnimatedEvidenceAILogo({
  variant = 'full',
  size = 'lg',
  showTagline,
  cinematic = false,
  className = '',
}) {
  return (
    <EvidenceAILogo
      variant={variant}
      size={size}
      showTagline={showTagline}
      animated
      cinematic={cinematic}
      className={className}
    />
  );
}
