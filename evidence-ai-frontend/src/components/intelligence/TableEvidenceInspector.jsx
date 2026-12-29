import { CheckCircle2, AlertTriangle, Table as TableIcon, Calculator } from 'lucide-react';

export default function TableEvidenceInspector({ tables = [], compact = false }) {
  if (!Array.isArray(tables) || tables.length === 0) {
    return (
      <div className="p-6 surface-panel rounded-xl text-center text-xs text-inkMuted space-y-1.5">
        <TableIcon size={22} className="mx-auto text-inkMuted" />
        <p>No structured tables or charts extracted for this view.</p>
      </div>
    );
  }

  return (
    <div className="space-y-3" data-testid="table-evidence-inspector">
      {tables.map((tbl, tIdx) => {
        const headers = tbl.headers || [];
        const rows = tbl.rows || [];
        const matchedSet = new Set(
          (tbl.matchedCells || []).map((mc) => `${mc.rowIndex}::${mc.colName}`)
        );
        const calc = tbl.calculation;
        const statsEntries = Object.entries(tbl.stats || {});

        return (
          <div
            key={tbl.tableId || tbl.id || tIdx}
            className="surface-panel rounded-xl overflow-hidden border border-borderSubtle text-xs"
          >
            {/* Header bar */}
            <div className="px-3.5 py-2.5 surface-muted border-b border-borderSubtle flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <TableIcon size={14} className="text-brand flex-shrink-0" />
                <span className="font-semibold text-ink truncate">
                  {tbl.tableTitle || `Table ${tIdx + 1}`}
                </span>
                {tbl.documentName && (
                  <span className="text-[11px] text-inkMuted truncate hidden sm:inline">
                    — {tbl.documentName}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2 text-[11px] font-mono text-inkMuted">
                <span className="uppercase px-1.5 py-0.5 rounded bg-surface border border-borderSubtle">
                  {tbl.sourceFormat || 'table'}
                </span>
                <span>
                  {tbl.sheetName ? `Sheet: ${tbl.sheetName}` : `p.${tbl.pageOrSlide || 1}`}
                </span>
                <span>
                  {tbl.totalRows ?? tbl.rowCount ?? rows.length}r × {headers.length}c
                </span>
              </div>
            </div>

            {/* Validated Calculation Proof Card */}
            {calc && (
              <div className="px-3.5 py-2.5 bg-emerald-500/8 border-b border-emerald-500/20 flex flex-wrap items-center justify-between gap-2">
                <div className="space-y-0.5">
                  <div className="flex items-center gap-1.5 font-semibold text-ink">
                    <Calculator size={13} className="text-emerald-600 dark:text-emerald-400" />
                    <span>{calc.summary}</span>
                  </div>
                  <p className="font-mono text-[11px] text-inkSecondary">{calc.formula}</p>
                </div>
                <span
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold border ${
                    calc.validated
                      ? 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'
                      : 'bg-amber-500/12 text-amber-700 dark:text-amber-300 border-amber-500/30'
                  }`}
                >
                  {calc.validated ? <CheckCircle2 size={12} /> : <AlertTriangle size={12} />}
                  <span>{calc.validated ? 'Validated vs Source' : 'Check Manually'}</span>
                </span>
              </div>
            )}

            {/* Structured Grid */}
            <div className={`overflow-x-auto ${compact ? 'max-h-52' : 'max-h-80'} overflow-y-auto`}>
              <table className="w-full border-collapse text-left">
                <thead className="sticky top-0 surface-muted border-b border-borderSubtle">
                  <tr>
                    <th className="px-2.5 py-2 text-[11px] font-mono text-inkMuted w-10">#</th>
                    {headers.map((h) => (
                      <th
                        key={h}
                        className="px-2.5 py-2 text-[11.5px] font-semibold text-ink whitespace-nowrap"
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-borderSubtle">
                  {rows.map((row, rIdx) => {
                    const actualIdx = row._rowIndex !== undefined ? row._rowIndex : rIdx;
                    return (
                      <tr key={actualIdx} className="hover:bg-mutedSurface/60">
                        <td className="px-2.5 py-1.5 font-mono text-[11px] text-inkMuted">
                          {actualIdx + 1}
                        </td>
                        {headers.map((col) => {
                          const isMatch = matchedSet.has(`${actualIdx}::${col}`);
                          return (
                            <td
                              key={col}
                              className={`px-2.5 py-1.5 text-[12px] whitespace-nowrap ${
                                isMatch
                                  ? 'bg-brand/15 font-semibold text-ink ring-1 ring-inset ring-brand/40'
                                  : 'text-inkSecondary'
                              }`}
                            >
                              {row[col] !== undefined && row[col] !== null && row[col] !== ''
                                ? String(row[col])
                                : '—'}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Numeric Stats Strip */}
            {statsEntries.length > 0 && (
              <div className="px-3.5 py-2 border-t border-borderSubtle surface-muted flex flex-wrap gap-2">
                {statsEntries.slice(0, 4).map(([col, st]) => (
                  <span
                    key={col}
                    className="text-[11px] font-mono px-2 py-0.5 rounded bg-surface border border-borderSubtle text-inkSecondary"
                  >
                    <strong>{col}:</strong> avg {st.avg} · min {st.min} · max {st.max} · sum {st.sum}
                  </span>
                ))}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

