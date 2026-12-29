/** Shared Recharts styling. Colours are CSS variables, so charts follow the light and dark themes. */
export const axisProps = {
  stroke: 'var(--border-strong)',
  tick: { fill: 'var(--text-secondary)', fontSize: 12, fontFamily: 'var(--font-sans)' },
  tickLine: false,
};

export const gridProps = { stroke: 'var(--border-subtle)', vertical: false };

export const tooltipProps = {
  cursor: { fill: 'var(--bg-muted)', opacity: 0.6 },
  contentStyle: {
    backgroundColor: 'var(--bg-elevated)',
    border: '1px solid var(--border-strong)',
    borderRadius: '10px',
    color: 'var(--text-primary)',
    fontFamily: 'var(--font-sans)',
    fontSize: '13px',
    padding: '8px 12px',
    boxShadow: 'var(--shadow-elevated)',
  },
  labelStyle: { color: 'var(--text-secondary)', fontWeight: 600, marginBottom: '2px' },
  itemStyle: { color: 'var(--text-primary)' },
};

export const legendProps = {
  iconType: 'circle',
  iconSize: 8,
  itemSorter: null,
  wrapperStyle: { fontSize: '13px', fontFamily: 'var(--font-sans)', paddingTop: '10px' },
  formatter: (value) => <span style={{ color: 'var(--text-secondary)' }}>{value}</span>,
};
