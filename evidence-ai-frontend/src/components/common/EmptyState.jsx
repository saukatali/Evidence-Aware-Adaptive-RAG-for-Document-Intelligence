import { FileQuestion } from 'lucide-react';

export default function EmptyState({
  icon: Icon = FileQuestion,
  title = 'No data found',
  description = 'No items match your current selection or search criteria.',
  actionButton = null,
  className = '',
  titleClassName = '',
}) {
  return (
    <div
      className={`flex flex-col items-center justify-center p-10 text-center surface-panel rounded-xl border-dashed ${className}`}
    >
      <div className="w-11 h-11 rounded-xl surface-muted flex items-center justify-center text-brand mb-3">
        <Icon size={20} />
      </div>
      <h3 className={`card-title mb-1.5 ${titleClassName}`}>{title}</h3>
      <p className="text-sm text-inkSecondary max-w-md mb-5 leading-relaxed">{description}</p>
      {actionButton && <div>{actionButton}</div>}
    </div>
  );
}
