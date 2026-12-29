import { CheckCircle2, AlertTriangle, XCircle, AlertOctagon } from 'lucide-react';

export default function EvidenceBadge({ status, showIcon = true, size = 'md', className = '' }) {
  const normalized = (status || 'Supported').toLowerCase();

  const configs = {
    supported: {
      style: 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border-emerald-500/30',
      icon: CheckCircle2,
      label: 'Supported',
    },
    'partially supported': {
      style: 'bg-amber-500/12 text-amber-700 dark:text-amber-300 border-amber-500/30',
      icon: AlertTriangle,
      label: 'Partially Supported',
    },
    partially_supported: {
      style: 'bg-amber-500/12 text-amber-700 dark:text-amber-300 border-amber-500/30',
      icon: AlertTriangle,
      label: 'Partially Supported',
    },
    unsupported: {
      style: 'bg-rose-500/12 text-rose-700 dark:text-rose-300 border-rose-500/30',
      icon: XCircle,
      label: 'Unsupported',
    },
    conflicting: {
      style: 'bg-orange-500/12 text-orange-700 dark:text-orange-300 border-orange-500/30',
      icon: AlertOctagon,
      label: 'Conflicting',
    },
    contradicted: {
      style: 'bg-orange-500/12 text-orange-700 dark:text-orange-300 border-orange-500/30',
      icon: AlertOctagon,
      label: 'Contradicted',
    },
  };

  const config = configs[normalized] || configs.supported;
  const Icon = config.icon;
  const padding = size === 'sm' ? 'px-2 py-0.5 text-[12px]' : 'px-2.5 py-1 text-xs';

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full font-semibold border whitespace-nowrap ${config.style} ${padding} ${className}`}
    >
      {showIcon && <Icon size={size === 'sm' ? 12 : 13} strokeWidth={2.2} />}
      <span>{config.label}</span>
    </span>
  );
}
