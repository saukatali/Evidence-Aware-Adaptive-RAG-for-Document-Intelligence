import { useState, useMemo } from 'react';
import { Network, Search, ArrowRight, Layers, Sparkles } from 'lucide-react';

const TYPE_STYLES = {
  main_topic: {
    bg: 'bg-brand/12 border-brand/40 text-brand',
    fill: '#D63A1B',
    label: 'Main Topic',
  },
  subtopic: {
    bg: 'bg-mutedSurface border-borderStrong text-inkSecondary',
    fill: '#A3693F',
    label: 'Subtopic',
  },
  technical_concept: {
    bg: 'bg-mutedSurface border-borderStrong text-inkSecondary',
    fill: '#756F66',
    label: 'Concept',
  },
  definition: {
    bg: 'bg-emerald-500/15 border-emerald-500/40 text-emerald-600 dark:text-emerald-400',
    fill: '#2F8F5B',
    label: 'Definition',
  },
  entity: {
    bg: 'bg-amber-500/15 border-amber-500/40 text-amber-600 dark:text-amber-400',
    fill: '#B7791F',
    label: 'Entity',
  },
};

export default function SlideKnowledgeGraph({ graph, loading, onSelectSlide }) {
  const [searchTerm, setSearchTerm] = useState('');
  const [typeFilter, setTypeFilter] = useState('all');
  const [selectedNodeId, setSelectedNodeId] = useState(null);

  const nodes = graph?.nodes || [];
  const edges = graph?.edges || [];

  const filteredNodes = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return nodes.filter((n) => {
      if (typeFilter !== 'all' && n.conceptType !== typeFilter) return false;
      if (q && !n.label.toLowerCase().includes(q) && !(n.definition || '').toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });
  }, [nodes, searchTerm, typeFilter]);

  const activeNode = useMemo(() => {
    if (selectedNodeId) {
      const found = filteredNodes.find((n) => n.id === selectedNodeId);
      if (found) return found;
    }
    return filteredNodes[0] || null;
  }, [filteredNodes, selectedNodeId]);

  const positionedGraph = useMemo(() => {
    const visible = filteredNodes.slice(0, 20);
    const idSet = new Set(visible.map((n) => n.id));
    const slideGroups = new Map();
    visible.forEach((n) => {
      const s = n.primarySlideNumber || 1;
      if (!slideGroups.has(s)) slideGroups.set(s, []);
      slideGroups.get(s).push(n);
    });

    const sortedSlides = Array.from(slideGroups.keys()).sort((a, b) => a - b);
    const width = 680;
    const height = 340;
    const colCount = Math.max(1, sortedSlides.length);
    const posMap = {};

    sortedSlides.forEach((sNum, colIdx) => {
      const group = slideGroups.get(sNum);
      const x = colCount === 1 ? width / 2 : 70 + (colIdx * (width - 140)) / (colCount - 1);
      group.forEach((node, rowIdx) => {
        const rowCount = group.length;
        const y = rowCount === 1 ? height / 2 : 54 + (rowIdx * (height - 108)) / (rowCount - 1);
        posMap[node.id] = { x, y, node };
      });
    });

    const visibleEdges = edges.filter((e) => idSet.has(e.source) && idSet.has(e.target));
    return { posMap, visible, visibleEdges, width, height };
  }, [filteredNodes, edges]);

  const connectedEdges = useMemo(() => {
    if (!activeNode) return [];
    const byId = {};
    nodes.forEach((n) => {
      byId[n.id] = n;
    });
    return edges
      .filter((e) => e.source === activeNode.id || e.target === activeNode.id)
      .map((e) => ({
        ...e,
        otherLabel: e.source === activeNode.id ? byId[e.target]?.label : byId[e.source]?.label,
        direction: e.source === activeNode.id ? 'outgoing' : 'incoming',
      }));
  }, [activeNode, edges, nodes]);

  if (loading) {
    return (
      <div className="p-8 text-center text-xs text-inkMuted">
        Constructing Slide-Level Concept Knowledge Graph...
      </div>
    );
  }

  if (nodes.length === 0) {
    return (
      <div className="p-8 surface-panel rounded-xl text-center space-y-2">
        <Network size={28} className="mx-auto text-inkMuted" />
        <p className="text-sm font-semibold text-ink">No Slide Knowledge Graph Indexed</p>
        <p className="text-xs text-inkMuted">
          Upload a .pptx deck with structured slide headings, bullets, diagrams, or definitions to inspect concept relationships.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Toolbar */}
      <div className="surface-panel rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 flex-1 min-w-[200px]">
          <div className="relative flex-1 max-w-xs">
            <Search size={13} className="absolute left-3 top-1/2 -translate-y-1/2 text-inkMuted" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Search concepts, definitions, or entities..."
              className="w-full pl-8 pr-3 py-1.5 rounded-lg input-field text-xs"
            />
          </div>
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="input-field rounded-lg px-2.5 py-1.5 text-xs font-medium"
          >
            <option value="all">All Types ({nodes.length})</option>
            <option value="main_topic">Main Topics</option>
            <option value="subtopic">Subtopics</option>
            <option value="technical_concept">Technical Concepts</option>
            <option value="definition">Definitions</option>
            <option value="entity">Entities</option>
          </select>
        </div>

        <div className="flex items-center gap-3 text-[12px] font-mono text-inkMuted">
          <span>{nodes.length} concepts</span>
          <span>•</span>
          <span>{edges.length} relationships</span>
        </div>
      </div>

      {/* Main Split: SVG Graph + Concept Drilldown */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7 surface-panel rounded-xl p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-ink flex items-center gap-1.5">
              <Network size={14} className="text-brand" />
              Slide-Ordered Concept Graph (Click a node to inspect & jump to slide)
            </span>
          </div>

          <div className="w-full overflow-x-auto bg-canvas rounded-lg border border-borderSubtle p-2">
            <svg
              viewBox={`0 0 ${positionedGraph.width} ${positionedGraph.height}`}
              className="w-full h-[320px] min-w-[520px]"
            >
              <defs>
                <marker
                  id="sg-arrow"
                  markerWidth="6"
                  markerHeight="6"
                  refX="14"
                  refY="3"
                  orient="auto"
                >
                  <path d="M0,0 L6,3 L0,6 Z" fill="var(--brand)" fillOpacity="0.55" />
                </marker>
              </defs>

              {positionedGraph.visibleEdges.map((e) => {
                const src = positionedGraph.posMap[e.source];
                const tgt = positionedGraph.posMap[e.target];
                if (!src || !tgt) return null;
                const highlighted =
                  activeNode && (e.source === activeNode.id || e.target === activeNode.id);
                return (
                  <g key={e.id}>
                    <line
                      x1={src.x}
                      y1={src.y}
                      x2={tgt.x}
                      y2={tgt.y}
                      stroke={highlighted ? 'var(--brand)' : 'var(--text-muted)'}
                      strokeOpacity={highlighted ? 0.8 : 0.25}
                      strokeWidth={highlighted ? 2 : 1.1}
                      markerEnd="url(#sg-arrow)"
                    />
                  </g>
                );
              })}

              {positionedGraph.visible.map((node) => {
                const pt = positionedGraph.posMap[node.id];
                if (!pt) return null;
                const st = TYPE_STYLES[node.conceptType] || TYPE_STYLES.technical_concept;
                const isSelected = activeNode?.id === node.id;
                const shortLabel =
                  node.label.length > 18 ? `${node.label.slice(0, 17)}...` : node.label;
                return (
                  <g
                    key={node.id}
                    onClick={() => setSelectedNodeId(node.id)}
                    className="cursor-pointer"
                  >
                    <circle
                      cx={pt.x}
                      cy={pt.y}
                      r={isSelected ? 15 : node.conceptType === 'main_topic' ? 13 : 10}
                      fill={st.fill}
                      fillOpacity={isSelected ? 0.95 : 0.78}
                      stroke={isSelected ? 'var(--text-primary)' : st.fill}
                      strokeWidth={isSelected ? 2.5 : 1}
                    />
                    <text
                      x={pt.x}
                      y={pt.y + 24}
                      textAnchor="middle"
                      fill="currentColor"
                      className="text-[11px] font-semibold fill-ink"
                    >
                      {shortLabel}
                    </text>
                    <text
                      x={pt.x}
                      y={pt.y + 3.5}
                      textAnchor="middle"
                      fill="#FFFFFF"
                      className="text-[11px] font-mono font-bold"
                    >
                      S{node.primarySlideNumber}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>

          {/* Clickable Chip Strip for All Filtered Concepts */}
          <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto pt-1">
            {filteredNodes.map((n) => {
              const st = TYPE_STYLES[n.conceptType] || TYPE_STYLES.technical_concept;
              const isSelected = activeNode?.id === n.id;
              return (
                <button
                  key={n.id}
                  type="button"
                  onClick={() => setSelectedNodeId(n.id)}
                  className={`px-2 py-1 rounded-md border text-[12px] font-medium flex items-center gap-1 transition-all ${
                    isSelected ? 'border-brand ring-1 ring-brand/40 ' + st.bg : st.bg
                  }`}
                >
                  <span>{n.label}</span>
                  <span className="font-mono text-[11px] opacity-80">S{n.primarySlideNumber}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Concept Detail & Slide Jump Panel */}
        <div className="lg:col-span-5 surface-panel rounded-xl p-4 space-y-4">
          {activeNode ? (
            <>
              <div className="space-y-1.5 border-b border-borderSubtle pb-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[12px] font-semibold px-2 py-0.5 rounded bg-brand/12 text-brand">
                    {(TYPE_STYLES[activeNode.conceptType] || TYPE_STYLES.technical_concept).label}
                  </span>
                  <span className="text-[12px] font-mono text-inkMuted">
                    Mentions: {activeNode.frequency}
                  </span>
                </div>
                <h3 className="card-title">{activeNode.label}</h3>
                {activeNode.definition && (
                  <p className="text-xs text-inkSecondary leading-relaxed bg-surface-muted p-2.5 rounded-lg border border-borderSubtle">
                    {activeNode.definition}
                  </p>
                )}
              </div>

              <div className="space-y-2">
                <span className="text-[12px] font-semibold text-inkMuted flex items-center gap-1">
                  <Layers size={12} /> Source Slide References
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {(activeNode.slideNumbers || [activeNode.primarySlideNumber]).map((sNum) => (
                    <button
                      key={sNum}
                      type="button"
                      onClick={() => {
                        const matchEl = (activeNode.sourceElements || []).find(
                          (se) => se.slideNumber === sNum
                        );
                        onSelectSlide?.(sNum, matchEl?.elementKey || '');
                      }}
                      className="px-2.5 py-1.5 rounded-lg btn-primary text-xs font-semibold inline-flex items-center gap-1"
                    >
                      <span>Open Slide {sNum}</span>
                      <ArrowRight size={12} />
                    </button>
                  ))}
                </div>
              </div>

              {activeNode.sourceElements?.length > 0 && (
                <div className="space-y-1.5">
                  <span className="text-[12px] font-semibold text-inkMuted block">
                    Slide Element Provenance
                  </span>
                  <div className="space-y-1.5 max-h-36 overflow-y-auto pr-1">
                    {activeNode.sourceElements.map((se, i) => (
                      <button
                        key={i}
                        type="button"
                        onClick={() => onSelectSlide?.(se.slideNumber, se.elementKey)}
                        className="w-full text-left p-2 rounded-lg surface-muted hover:border-brand/40 border border-borderSubtle text-[12px] space-y-0.5 transition-colors"
                      >
                        <div className="flex items-center justify-between font-mono text-xs text-brand font-bold">
                          <span>Slide {se.slideNumber}</span>
                          <span>{se.elementType} ({se.elementKey})</span>
                        </div>
                        <p className="text-inkSecondary line-clamp-2">{se.snippet}</p>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {connectedEdges.length > 0 && (
                <div className="space-y-1.5">
                  <span className="text-[12px] font-semibold text-inkMuted flex items-center gap-1">
                    <Sparkles size={12} /> Concept Relationships ({connectedEdges.length})
                  </span>
                  <div className="space-y-1 max-h-36 overflow-y-auto pr-1">
                    {connectedEdges.slice(0, 8).map((ce) => (
                      <div
                        key={ce.id}
                        className="p-2 rounded-lg surface-muted border border-borderSubtle text-[12px] flex items-center justify-between gap-2"
                      >
                        <span className="text-inkSecondary truncate">
                          <span className="font-mono text-brand">{ce.relationship}</span>{' '}
                          <strong className="text-ink">{ce.otherLabel}</strong>
                        </span>
                        <button
                          type="button"
                          onClick={() => onSelectSlide?.(ce.evidenceSlideNumber, '')}
                          className="text-xs font-mono font-bold text-brand hover:underline flex-shrink-0"
                        >
                          Slide {ce.evidenceSlideNumber}
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : (
            <p className="text-xs text-inkMuted">Select a concept node to inspect provenance.</p>
          )}
        </div>
      </div>
    </div>
  );
}

