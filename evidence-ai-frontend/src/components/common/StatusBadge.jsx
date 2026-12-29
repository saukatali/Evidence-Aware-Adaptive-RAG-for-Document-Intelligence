export default function StatusBadge({ status, className = '' }) {
  const normalized = (status || '').toLowerCase();

  const styles = {
    indexed: 'bg-emerald-500/12 text-emerald-600 dark:text-emerald-400 border-emerald-500/25',
    completed: 'bg-emerald-500/12 text-emerald-600 dark:text-emerald-400 border-emerald-500/25',
    processed: 'bg-mutedSurface text-inkSecondary border-borderSubtle',
    processing: 'bg-amber-500/12 text-amber-600 dark:text-amber-300 border-amber-500/25',
    extracting: 'bg-amber-500/12 text-amber-600 dark:text-amber-300 border-amber-500/25',
    ocr_processing: 'bg-brand/12 text-brand border-brand/25',
    chunking: 'bg-amber-500/12 text-amber-600 dark:text-amber-300 border-amber-500/25',
    embedding: 'bg-amber-500/12 text-amber-600 dark:text-amber-300 border-amber-500/25',
    indexing: 'bg-amber-500/12 text-amber-600 dark:text-amber-300 border-amber-500/25',
    queued: 'bg-mutedSurface text-inkSecondary border-borderSubtle',
    uploaded: 'bg-mutedSurface text-inkSecondary border-borderSubtle',
    failed: 'bg-rose-500/12 text-rose-600 dark:text-rose-400 border-rose-500/25',
  };

  const dotColors = {
    indexed: 'bg-emerald-500',
    completed: 'bg-emerald-500',
    processed: 'bg-ink',
    processing: 'bg-amber-500 animate-pulse',
    extracting: 'bg-amber-500 animate-pulse',
    ocr_processing: 'bg-brand animate-pulse',
    chunking: 'bg-amber-500 animate-pulse',
    embedding: 'bg-amber-500 animate-pulse',
    indexing: 'bg-amber-500 animate-pulse',
    queued: 'bg-inkMuted animate-pulse',
    uploaded: 'bg-inkMuted',
    failed: 'bg-rose-500',
  };

  const style = styles[normalized] || styles.uploaded;
  const dot = dotColors[normalized] || dotColors.uploaded;

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[12px] font-semibold border ${style} ${className}`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${dot}`} />
      <span>{status || 'Pending'}</span>
    </span>
  );
}
