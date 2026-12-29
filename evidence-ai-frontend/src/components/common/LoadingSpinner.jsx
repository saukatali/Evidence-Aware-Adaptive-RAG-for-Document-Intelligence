export default function LoadingSpinner({ size = 'md', text = 'Loading…' }) {
  const sizeMap = {
    sm: 'w-4 h-4 border-2',
    md: 'w-7 h-7 border-2',
    lg: 'w-9 h-9 border-[3px]',
  };

  return (
    <div className="flex flex-col items-center justify-center p-8 gap-3">
      <div
        className={`${sizeMap[size] || sizeMap.md} rounded-full border-brand border-t-transparent animate-spin`}
      />
      {text && <p className="text-xs font-medium text-inkMuted">{text}</p>}
    </div>
  );
}
