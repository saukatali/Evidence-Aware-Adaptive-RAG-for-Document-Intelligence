import EvidenceAILogo from './EvidenceAILogo';

export default function Logo({ collapsed = false, variant = 'navbar', size = 'sm', className = '' }) {
  return (
    <EvidenceAILogo
      variant={variant}
      size={size}
      collapsed={collapsed}
      animated={variant === 'loading'}
      className={className}
    />
  );
}
