import { CheckCircle2, AlertTriangle, XCircle, GitFork, RefreshCw } from 'lucide-react';

export default function MultiHopVisualizer({ trace = [], gaps = [], diagnostics = null }) {
  if (!Array.isArray(trace) || trace.length === 0) return null;

  const statusMeta = (st) => {
    if (st === 'satisfied') {
      return {
        icon: CheckCircle2,
        cls: 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border-emerald-500/30',
        label: 'Satisfied',
      };
    }
    if (st === 'partial') {
      return {
        icon: AlertTriangle,
        cls: 'bg-amber-500/12 text-amber-700 dark:text-amber-300 border-amber-500/30',
        label: 'Partial',
      };
    }
    return {
      icon: XCircle,
      cls: 'bg-rose-500/12 text-rose-700 dark:text-rose-300 border-rose-500/30',
      label: 'Missing',
    };
  };

  return (
    <div
      data-testid="multi-hop-visualizer"
      className="p-3.5 rounded-xl surface-panel border border-borderSubtle space-y-3 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 font-semibold text-ink">
          <GitFork size={14} className="text-brand" />
          <span>Multi-Hop Reasoning Trace</span>
        </span>
        {diagnostics && (
          <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-mono text-inkMuted">
            <span>{diagnostics.totalHops} hop(s)</span>
            <span>•</span>
            <span>{diagnostics.reflectionPasses || 0} reflection pass(es)</span>
            {diagnostics.graphChunksAdded > 0 && (
              <>
                <span>•</span>
                <span className="text-brand">+{diagnostics.graphChunksAdded} KG chunk(s)</span>
              </>
            )}
          </div>
        )}
      </div>

      <ol className="space-y-2 relative border-l border-borderSubtle pl-3.5 ml-1">
        {trace.map((hop) => {
          const meta = statusMeta(hop.status);
          const Icon = meta.icon;
          return (
            <li key={hop.hopIndex} className="space-y-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 font-medium text-ink min-w-0">
                  <span className="font-mono text-[11px] text-brand font-bold">
                    H{hop.hopIndex}
                  </span>
                  <span className="truncate">{hop.subQuery}</span>
                </div>
                <span
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-semibold border ${meta.cls}`}
                >
                  <Icon size={11} />
                  <span>{meta.label}</span>
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-2 text-[11px] text-inkMuted">
                <span>{hop.chunksFound} chunk(s)</span>
                {hop.docsHit?.length > 0 && (
                  <span className="truncate max-w-[260px]">· {hop.docsHit.join(', ')}</span>
                )}
                {hop.reflected && (
                  <span className="inline-flex items-center gap-1 text-brand font-medium">
                    <RefreshCw size={10} />
                    Reflected: "{hop.reflectionQuery}"
                  </span>
                )}
              </div>

              {hop.missingTerms?.length > 0 && (
                <p className="text-[11px] text-amber-600 dark:text-amber-400">
                  Uncovered terms: {hop.missingTerms.join(', ')}
                </p>
              )}
            </li>
          );
        })}
      </ol>

      {gaps.length > 0 && (
        <div className="p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/25 space-y-1 text-[11.5px]">
          <span className="font-semibold text-amber-600 dark:text-amber-400 block">
            Unresolved Evidence Gaps ({gaps.length})
          </span>
          {gaps.map((g, i) => (
            <p key={i} className="text-inkSecondary">
              • Hop {g.hopIndex}: {g.gapReason}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

