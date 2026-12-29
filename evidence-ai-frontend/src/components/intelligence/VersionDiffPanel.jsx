import { useState } from 'react';
import { GitCompare, PlusCircle, MinusCircle, Edit3, Table as TableIcon } from 'lucide-react';
import { intelligenceService } from '../../services/intelligenceService';
import toast from 'react-hot-toast';

export default function VersionDiffPanel({ documents = [] }) {
  const [oldDocId, setOldDocId] = useState('');
  const [newDocId, setNewDocId] = useState('');
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState(null);

  const effectiveOldDocId = oldDocId || (documents.length >= 2 ? documents[1].id : '');
  const effectiveNewDocId = newDocId || (documents.length >= 2 ? documents[0].id : '');

  const handleCompare = async (e) => {
    e?.preventDefault();
    if (!effectiveOldDocId || !effectiveNewDocId || effectiveOldDocId === effectiveNewDocId) {
      toast.error('Select two distinct documents to compare versions.');
      return;
    }
    setRunning(true);
    try {
      const res = await intelligenceService.compareVersions({
        oldDocumentId: effectiveOldDocId,
        newDocumentId: effectiveNewDocId,
      });
      setResult(res?.data || null);
      toast.success('Version comparison complete');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Version diff failed');
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-4" data-testid="version-diff-panel">
      <form onSubmit={handleCompare} className="surface-panel rounded-xl p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="card-title">Document Version Diff & Change Tracking</h2>
            <p className="text-sm text-inkMuted mt-0.5">
              Compare an older and newer version to inspect added, removed, and modified facts plus table cell changes.
            </p>
          </div>
          <button
            type="submit"
            disabled={running || !effectiveOldDocId || !effectiveNewDocId || effectiveOldDocId === effectiveNewDocId}
            className="px-4 py-2 rounded-lg btn-primary text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-45 self-start sm:self-auto"
          >
            <GitCompare size={14} />
            <span>{running ? 'Comparing...' : 'Track Changes'}</span>
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <label className="space-y-1 text-xs">
            <span className="font-semibold text-inkMuted">Baseline (Older Version)</span>
            <select
              value={effectiveOldDocId}
              onChange={(e) => setOldDocId(e.target.value)}
              className="w-full input-field rounded-lg px-3 py-2 text-xs"
            >
              <option value="">Select baseline document...</option>
              {documents.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
          <label className="space-y-1 text-xs">
            <span className="font-semibold text-inkMuted">Target (Newer Version)</span>
            <select
              value={effectiveNewDocId}
              onChange={(e) => setNewDocId(e.target.value)}
              className="w-full input-field rounded-lg px-3 py-2 text-xs"
            >
              <option value="">Select newer document...</option>
              {documents.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
        </div>
      </form>

      {result && (
        <div className="space-y-4">
          <div className="surface-panel rounded-xl p-4 space-y-2">
            <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
              <span className="px-2.5 py-0.5 rounded-md bg-brand/12 text-brand font-bold">
                Similarity: {Math.round((result.overallSimilarity || 0) * 100)}%
              </span>
              <span className="px-2 py-0.5 rounded-md bg-emerald-500/12 text-emerald-700 dark:text-emerald-300">
                +{result.addedSections?.length || 0} Added
              </span>
              <span className="px-2 py-0.5 rounded-md bg-rose-500/12 text-rose-700 dark:text-rose-300">
                −{result.removedSections?.length || 0} Removed
              </span>
              <span className="px-2 py-0.5 rounded-md bg-amber-500/12 text-amber-700 dark:text-amber-300">
                ~{result.modifiedFacts?.length || 0} Modified
              </span>
              <span className="px-2 py-0.5 rounded-md surface-muted text-inkSecondary">
                {result.tableChanges?.length || 0} Table Diffs
              </span>
            </div>
            <p className="text-xs text-inkSecondary leading-relaxed">{result.changeSummary}</p>
          </div>

          {result.modifiedFacts?.length > 0 && (
            <div className="surface-panel rounded-xl p-4 space-y-2.5">
              <h3 className="text-xs font-semibold text-amber-600 dark:text-amber-400 flex items-center gap-1.5">
                <Edit3 size={14} />
                Modified Statements ({result.modifiedFacts.length})
              </h3>
              <div className="space-y-2">
                {result.modifiedFacts.slice(0, 10).map((m, idx) => (
                  <div key={idx} className="p-3 rounded-lg surface-muted border border-borderSubtle text-xs space-y-1.5">
                    <div className="flex items-center justify-between gap-2 text-[11px] font-mono text-inkMuted">
                      <span>Similarity: {Math.round((m.similarity || 0) * 100)}%</span>
                      {m.changeImpact && (
                        <span
                          className={`px-2 py-0.5 rounded font-sans font-semibold ${
                            m.changeImpact === 'contradicts_previous'
                              ? 'bg-orange-500/15 text-orange-600 dark:text-orange-400'
                              : m.changeImpact === 'rephrased_equivalent'
                                ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400'
                                : 'bg-amber-500/15 text-amber-600 dark:text-amber-400'
                          }`}
                        >
                          {m.changeImpact.replace(/_/g, ' ')}
                        </span>
                      )}
                    </div>
                    <p className="text-rose-600 dark:text-rose-400 line-through">− {m.oldText}</p>
                    <p className="text-emerald-700 dark:text-emerald-300">+ {m.newText}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="surface-panel rounded-xl p-4 space-y-2">
              <h3 className="text-xs font-semibold text-emerald-600 dark:text-emerald-400 flex items-center gap-1.5">
                <PlusCircle size={14} />
                Added Content ({result.addedSections?.length || 0})
              </h3>
              {result.addedSections?.length ? (
                <ul className="space-y-1.5 text-xs">
                  {result.addedSections.slice(0, 10).map((a, i) => (
                    <li key={i} className="p-2 rounded-lg bg-emerald-500/8 border border-emerald-500/20 text-inkSecondary">
                      {a.text}
                      {a.pageNumber && <span className="ml-2 font-mono text-[10.5px] text-inkMuted">p.{a.pageNumber}</span>}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-inkMuted">No newly added statements.</p>
              )}
            </div>

            <div className="surface-panel rounded-xl p-4 space-y-2">
              <h3 className="text-xs font-semibold text-rose-600 dark:text-rose-400 flex items-center gap-1.5">
                <MinusCircle size={14} />
                Removed Content ({result.removedSections?.length || 0})
              </h3>
              {result.removedSections?.length ? (
                <ul className="space-y-1.5 text-xs">
                  {result.removedSections.slice(0, 10).map((r, i) => (
                    <li key={i} className="p-2 rounded-lg bg-rose-500/8 border border-rose-500/20 text-inkSecondary">
                      {r.text}
                      {r.pageNumber && <span className="ml-2 font-mono text-[10.5px] text-inkMuted">p.{r.pageNumber}</span>}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-inkMuted">No removed statements.</p>
              )}
            </div>
          </div>

          {result.tableChanges?.length > 0 && (
            <div className="surface-panel rounded-xl p-4 space-y-2.5">
              <h3 className="text-xs font-semibold text-ink flex items-center gap-1.5">
                <TableIcon size={14} className="text-brand" />
                Structured Table Changes ({result.tableChanges.length})
              </h3>
              {result.tableChanges.map((tc, i) => (
                <div key={i} className="p-3 rounded-lg surface-muted border border-borderSubtle text-xs space-y-1.5">
                  <div className="flex items-center justify-between font-semibold text-ink">
                    <span>{tc.tableTitle}</span>
                    <span className="font-mono text-[11px] text-brand">{tc.changeType.replace(/_/g, ' ')}</span>
                  </div>
                  {(tc.cellChanges || []).slice(0, 8).map((cc, ci) => (
                    <p key={ci} className="font-mono text-[11px] text-inkSecondary">
                      [{cc.rowKey}] {cc.column}: <span className="text-rose-500">{cc.oldValue ?? '∅'}</span> →{' '}
                      <span className="text-emerald-600 dark:text-emerald-400">{cc.newValue}</span>
                    </p>
                  ))}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
