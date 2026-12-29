import { useState } from 'react';
import { useNavigate } from 'react-router-dom';

const WIDTH = 520;
const HEIGHT = 280;
const MAX_NODES = 12;

const shorten = (name) => (name.length > 20 ? `${name.slice(0, 18)}…` : name);

/**
 * Documents and the similarity links the backend found between them. A still SVG: thicker lines mean
 * closer documents, and pointing at a document picks out its links.
 */
export default function CorpusMap({ documents = [], relationships = [] }) {
  const navigate = useNavigate();
  const [activeId, setActiveId] = useState(null);

  if (documents.length === 0) {
    return (
      <p className="py-12 text-center text-sm text-inkMuted">
        Add a document to see how your files relate to each other.
      </p>
    );
  }

  const shown = documents.slice(0, MAX_NODES);
  const nodes = shown.map((doc, i) => {
    const angle = -Math.PI / 2 + (i / shown.length) * Math.PI * 2;
    return {
      doc,
      x: WIDTH / 2 + Math.cos(angle) * (shown.length === 1 ? 0 : 168),
      y: HEIGHT / 2 + Math.sin(angle) * (shown.length === 1 ? 0 : 98),
      above: Math.sin(angle) < -0.2,
    };
  });
  const byId = new Map(nodes.map((n) => [n.doc.id, n]));
  const links = relationships.filter((r) => byId.has(r.sourceId) && byId.has(r.targetId));
  const touches = (link, id) => link.sourceId === id || link.targetId === id;
  const isNear = (id) => id === activeId || links.some((l) => touches(l, activeId) && touches(l, id));

  return (
    <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="w-full h-auto" role="group" aria-label={`${shown.length} documents, ${links.length} similarity links`}>
      {links.map((link) => {
        const a = byId.get(link.sourceId);
        const b = byId.get(link.targetId);
        const lit = activeId && touches(link, activeId);
        return (
          <line
            key={`${link.sourceId}-${link.targetId}`}
            x1={a.x}
            y1={a.y}
            x2={b.x}
            y2={b.y}
            stroke={lit ? 'var(--brand)' : 'var(--text-muted)'}
            strokeOpacity={lit ? 0.9 : activeId ? 0.15 : 0.45}
            strokeWidth={1 + link.similarity * 3}
          >
            <title>{`${link.sourceTitle} and ${link.targetTitle}: ${Math.round(link.similarity * 100)}% similar`}</title>
          </line>
        );
      })}
      {nodes.map(({ doc, x, y, above }) => {
        const open = () => navigate(`/documents/${doc.id}`);
        return (
          <g
            key={doc.id}
            role="link"
            tabIndex={0}
            aria-label={`Open ${doc.name}`}
            className="cursor-pointer transition-opacity"
            opacity={activeId && !isNear(doc.id) ? 0.35 : 1}
            onClick={open}
            onKeyDown={(e) => e.key === 'Enter' && open()}
            onPointerEnter={() => setActiveId(doc.id)}
            onPointerLeave={() => setActiveId(null)}
            onFocus={() => setActiveId(doc.id)}
            onBlur={() => setActiveId(null)}
          >
            <circle cx={x} cy={y} r={22} fill="transparent" />
            <circle
              cx={x}
              cy={y}
              r={7}
              fill={doc.id === activeId ? 'var(--brand)' : 'var(--bg-surface)'}
              stroke="var(--brand)"
              strokeWidth={2}
            />
            <text
              x={x}
              y={above ? y - 15 : y + 24}
              textAnchor="middle"
              fontSize={13}
              fill="var(--text-secondary)"
              stroke="var(--bg-surface)"
              strokeWidth={4}
              paintOrder="stroke"
            >
              {shorten(doc.name)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
