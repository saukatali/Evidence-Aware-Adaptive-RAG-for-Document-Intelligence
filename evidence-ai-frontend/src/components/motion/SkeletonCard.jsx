export function MetricSkeleton() {
  return (
    <div className="surface-panel rounded-xl p-5 space-y-3 animate-pulse">
      <div className="flex items-start justify-between">
        <div className="space-y-2 flex-1">
          <div className="h-3 w-24 rounded surface-muted" />
          <div className="h-7 w-20 rounded-md surface-muted" />
          <div className="h-2.5 w-28 rounded surface-muted" />
        </div>
        <div className="w-10 h-10 rounded-lg surface-muted" />
      </div>
    </div>
  );
}

export function DocumentCardSkeleton() {
  return (
    <div className="surface-panel rounded-xl p-5 space-y-4 animate-pulse">
      <div className="flex items-start justify-between">
        <div className="w-9 h-9 rounded-lg surface-muted" />
        <div className="h-5 w-16 rounded-full surface-muted" />
      </div>
      <div className="space-y-2">
        <div className="h-4 w-3/4 rounded surface-muted" />
        <div className="h-3 w-1/2 rounded surface-muted" />
      </div>
      <div className="h-10 w-full rounded-lg surface-muted" />
    </div>
  );
}
