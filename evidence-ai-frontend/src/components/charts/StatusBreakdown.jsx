import { AlertOctagon, AlertTriangle, CheckCircle2, XCircle } from 'lucide-react';

const STATUS_STYLE = {
  Supported: { icon: CheckCircle2, text: 'text-emerald-500', bar: 'bg-emerald-500' },
  'Partially Supported': { icon: AlertTriangle, text: 'text-amber-500', bar: 'bg-amber-500' },
  Unsupported: { icon: XCircle, text: 'text-rose-500', bar: 'bg-rose-500' },
  Conflicting: { icon: AlertOctagon, text: 'text-orange-500', bar: 'bg-orange-500' },
};

/** Claims per verification status. Status colours only; brand orange never appears here. */
export default function StatusBreakdown({ breakdown }) {
  if (breakdown.total === 0) {
    return (
      <p className="py-10 text-center text-sm text-inkMuted">
        Nothing verified yet. Ask a question about your documents to see results here.
      </p>
    );
  }
  return (
    <ul className="space-y-4">
      {breakdown.rows.map(({ status, count, share }) => {
        const { icon: Icon, text, bar } = STATUS_STYLE[status];
        return (
          <li key={status}>
            <div className="flex items-center gap-2 text-sm">
              <Icon size={15} className={text} aria-hidden="true" />
              <span className="text-inkSecondary">{status}</span>
              <span className="ml-auto font-semibold text-ink tabular-nums">{count}</span>
              <span className="w-10 text-right text-inkMuted tabular-nums">{share}%</span>
            </div>
            <div className="mt-2 h-1.5 rounded-full bg-mutedSurface overflow-hidden">
              <div className={`h-full rounded-full ${bar}`} style={{ width: `${share}%` }} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
