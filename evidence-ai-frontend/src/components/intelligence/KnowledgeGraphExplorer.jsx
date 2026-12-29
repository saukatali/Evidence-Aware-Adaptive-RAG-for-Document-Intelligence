import { useState, useEffect, useMemo, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Network,
  Search,
  RefreshCw,
  ExternalLink,
  GitBranch,
  ArrowRight,
  FileText,
} from 'lucide-react';
import { intelligenceService } from '../../services/intelligenceService';
import toast from 'react-hot-toast';

const ENTITY_COLORS = {
  SYSTEM: { fill: '#D63A1B', badge: 'bg-brand/12 text-brand border-brand/30', label: 'System / Tech' },
  CONCEPT: { fill: '#756F66', badge: 'bg-mutedSurface text-inkSecondary border-borderStrong', label: 'Concept' },
  ORG: { fill: '#2F8F5B', badge: 'bg-emerald-500/12 text-emerald-600 dark:text-emerald-400 border-emerald-500/30', label: 'Organization' },
  METRIC: { fill: '#B7791F', badge: 'bg-amber-500/12 text-amber-600 dark:text-amber-400 border-amber-500/30', label: 'Metric' },
  PERSON: { fill: '#7C3AED', badge: 'bg-violet-500/12 text-violet-600 dark:text-violet-400 border-violet-500/30', label: 'Person' },
};

export default function KnowledgeGraphExplorer({ documentId = null, compact = false }) {
  const navigate = useNavigate();
  const [graph, setGraph] = useState(null);
  const [loading, setLoading] = useState(true);
  const [rebuilding, setRebuilding] = useState(false);
  const [search, setSearch] = useState('');
  const [entityType, setEntityType] = useState('ALL');
  const [crossDocOnly, setCrossDocOnly] = useState(false);
  const [selectedNodeId, setSelectedNodeId] = useState(null);

  const loadGraph = useCallback(async () => {
    setLoading(true);
    try {
      const res = documentId
        ? await intelligenceService.getDocumentGraph(documentId, { entityType, search })
        : await intelligenceService.getWorkspaceGraph({ entityType, search, limitNodes: 90 });
      setGraph(res?.data || { nodes: [], edges: [], stats: {} });
    } catch {
      toast.error('Failed to load Knowledge Graph');
      setGraph({ nodes: [], edges: [], stats: {} });
    } finally {
      setLoading(false);
    }
  }, [documentId, entityType, search]);

  useEffect(() => {
    const t = setTimeout(() => {
      loadGraph();
    }, 0);
    return () => clearTimeout(t);
  }, [loadGraph]);

  const handleRebuild = async () => {
    setRebuilding(true);
    try {
      const res = await intelligenceService.rebuildGraph(documentId);
      const d = res?.data || {};
      toast.success(
        `Graph rebuilt: ${d.entitiesCreated ?? 0} entities, ${d.relationshipsCreated ?? 0} links`
      );
      await loadGraph();
    } catch {
      toast.error('Could not rebuild Knowledge Graph');
    } finally {
      setRebuilding(false);
    }
  };

  const nodes = useMemo(() => graph?.nodes || [], [graph]);
  const edges = useMemo(() => graph?.edges || [], [graph]);

  const filteredData = useMemo(() => {
    const q = search.trim().toLowerCase();
    const visibleEdgesRaw = crossDocOnly ? edges.filter((e) => e.isCrossDocument) : edges;
    const edgeNodeIds = new Set();
    visibleEdgesRaw.forEach((e) => {
      edgeNodeIds.add(e.source);
      edgeNodeIds.add(e.target);
    });

    const filteredNodes = nodes.filter((n) => {
      if (crossDocOnly && !edgeNodeIds.has(n.id)) return false;
      if (q && !n.label.toLowerCase().includes(q) && !(n.evidenceSnippet || '').toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });

    const keptIds = new Set(filteredNodes.map((n) => n.id));
    const filteredEdges = visibleEdgesRaw.filter(
      (e) => keptIds.has(e.source) && keptIds.has(e.target)
    );
    return { filteredNodes, filteredEdges };
  }, [nodes, edges, search, crossDocOnly]);

  const activeNode = useMemo(() => {
    if (selectedNodeId) {
      const found = filteredData.filteredNodes.find((n) => n.id === selectedNodeId);
      if (found) return found;
    }
    return filteredData.filteredNodes[0] || null;
  }, [filteredData.filteredNodes, selectedNodeId]);

  const layout = useMemo(() => {
    const visible = filteredData.filteredNodes.slice(0, compact ? 18 : 28);
    const idSet = new Set(visible.map((n) => n.id));
    const width = 720;
    const height = compact ? 310 : 380;
    const cx = width / 2;
    const cy = height / 2;

    // Group by document into clean radial clusters
    const byDoc = new Map();
    visible.forEach((n) => {
      if (!byDoc.has(n.documentId)) byDoc.set(n.documentId, []);
      byDoc.get(n.documentId).push(n);
    });
    const docKeys = Array.from(byDoc.keys());
    const posMap = {};

    if (docKeys.length === 1) {
      const grp = byDoc.get(docKeys[0]);
      grp.forEach((node, idx) => {
        const angle = (2 * Math.PI * idx) / Math.max(1, grp.length) - Math.PI / 2;
        const r = grp.length <= 6 ? 110 : idx % 2 === 0 ? 135 : 82;
        posMap[node.id] = { x: cx + r * Math.cos(angle), y: cy + r * Math.sin(angle), node };
      });
    } else {
      docKeys.forEach((dk, dIdx) => {
        const grp = byDoc.get(dk);
        const clusterAngle = (2 * Math.PI * dIdx) / docKeys.length - Math.PI / 2;
        const clusterR = docKeys.length <= 3 ? 115 : 138;
        const ccx = cx + clusterR * Math.cos(clusterAngle);
        const ccy = cy + clusterR * Math.sin(clusterAngle);
        grp.forEach((node, nIdx) => {
          const a = (2 * Math.PI * nIdx) / Math.max(1, grp.length);
          const nr = grp.length === 1 ? 0 : Math.min(72, 26 + grp.length * 6);
          posMap[node.id] = {
            x: Math.max(48, Math.min(width - 48, ccx + nr * Math.cos(a))),
            y: Math.max(40, Math.min(height - 40, ccy + nr * Math.sin(a))),
            node,
          };
        });
      });
    }

    const visibleEdges = filteredData.filteredEdges.filter(
      (e) => idSet.has(e.source) && idSet.has(e.target)
    );
    return { visible, visibleEdges, posMap, width, height };
  }, [filteredData, compact]);

  const activeNodeEdges = useMemo(() => {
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
        otherDoc: e.source === activeNode.id ? byId[e.target]?.documentName : byId[e.source]?.documentName,
        direction: e.source === activeNode.id ? 'out' : 'in',
      }));
  }, [activeNode, nodes, edges]);

  return (
    <div className="space-y-4" data-testid="knowledge-graph-explorer">
      {/* Toolbar */}
      <div className="surface-panel rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 flex-1 min-w-[220px]">
          <div className="relative flex-1 min-w-[180px] max-w-xs">
            <Search size={13} className="absolute left-3 top-1/2 -translate-y-1/2 text-inkMuted" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter entities or evidence..."
              className="w-full pl-8 pr-3 py-1.5 rounded-lg input-field text-xs"
            />
          </div>

          <select
            value={entityType}
            onChange={(e) => setEntityType(e.target.value)}
            className="input-field rounded-lg px-2.5 py-1.5 text-xs font-medium"
          >
            <option value="ALL">All Entity Types</option>
            <option value="SYSTEM">Systems & Tech</option>
            <option value="CONCEPT">Concepts</option>
            <option value="ORG">Organizations</option>
            <option value="METRIC">Metrics</option>
            <option value="PERSON">People</option>
          </select>

          {!documentId && (
            <button
              type="button"
              onClick={() => setCrossDocOnly((p) => !p)}
              className={`px-2.5 py-1.5 rounded-lg text-xs font-semibold border inline-flex items-center gap-1.5 transition-colors ${
                crossDocOnly
                  ? 'bg-brand/12 text-brand border-brand/35'
                  : 'btn-secondary text-inkMuted'
              }`}
            >
              <GitBranch size={13} />
              <span>Cross-Doc Links Only</span>
            </button>
          )}
        </div>

        <div className="flex items-center gap-3 text-[12px] font-mono text-inkMuted">
          <span>{graph?.stats?.entityCount ?? nodes.length} entities</span>
          <span>•</span>
          <span>{graph?.stats?.relationshipCount ?? edges.length} verified edges</span>
          {!documentId && (
            <>
              <span>•</span>
              <span className="text-brand">{graph?.stats?.crossDocumentLinkCount ?? 0} cross-doc</span>
            </>
          )}
          <button
            type="button"
            onClick={handleRebuild}
            disabled={rebuilding}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg btn-secondary text-xs font-sans font-semibold disabled:opacity-50"
          >
            <RefreshCw size={12} className={rebuilding ? 'animate-spin' : ''} />
            <span>{rebuilding ? 'Rebuilding...' : 'Rebuild'}</span>
          </button>
        </div>
      </div>

      {loading ? (
        <div className="surface-panel rounded-xl p-10 text-center text-xs text-inkMuted">
          Loading document-aware Knowledge Graph...
        </div>
      ) : filteredData.filteredNodes.length === 0 ? (
        <div className="surface-panel rounded-xl p-10 text-center space-y-2">
          <Network size={28} className="mx-auto text-inkMuted" />
          <p className="text-sm font-semibold text-ink">No matching entities found</p>
          <p className="text-xs text-inkMuted">
            Try clearing filters or click Rebuild to re-index entities and evidence-backed relationships.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* Interactive SVG Graph */}
          <div className="lg:col-span-8 surface-panel rounded-xl p-4 space-y-3">
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-ink flex items-center gap-1.5">
                <Network size={14} className="text-brand" />
                <span>
                  {documentId
                    ? 'Document Entity & Relationship Graph'
                    : 'Cross-Document Knowledge Graph'}
                </span>
              </span>
              <span className="text-[11px] text-inkMuted">
                Dashed orange lines denote cross-document shared entities
              </span>
            </div>

            <div className="w-full overflow-x-auto bg-canvas rounded-lg border border-borderSubtle p-2">
              <svg
                viewBox={`0 0 ${layout.width} ${layout.height}`}
                className="w-full min-w-[540px]"
                style={{ height: compact ? '310px' : '370px' }}
              >
                {layout.visibleEdges.map((e) => {
                  const s = layout.posMap[e.source];
                  const t = layout.posMap[e.target];
                  if (!s || !t) return null;
                  const hi =
                    activeNode && (e.source === activeNode.id || e.target === activeNode.id);
                  return (
                    <line
                      key={e.id}
                      x1={s.x}
                      y1={s.y}
                      x2={t.x}
                      y2={t.y}
                      stroke={e.isCrossDocument ? '#D63A1B' : hi ? 'var(--brand)' : 'var(--text-muted)'}
                      strokeOpacity={hi ? 0.85 : e.isCrossDocument ? 0.55 : 0.25}
                      strokeWidth={hi ? 2.1 : e.isCrossDocument ? 1.6 : 1}
                      strokeDasharray={e.isCrossDocument ? '5 4' : undefined}
                    />
                  );
                })}

                {layout.visible.map((node) => {
                  const pt = layout.posMap[node.id];
                  if (!pt) return null;
                  const st = ENTITY_COLORS[node.entityType] || ENTITY_COLORS.CONCEPT;
                  const isSel = activeNode?.id === node.id;
                  const label =
                    node.label.length > 16 ? `${node.label.slice(0, 15)}…` : node.label;
                  const radius = isSel ? 15 : Math.min(13, 8 + Math.log2((node.frequency || 1) + 1) * 2);
                  return (
                    <g
                      key={node.id}
                      onClick={() => setSelectedNodeId(node.id)}
                      className="cursor-pointer"
                    >
                      <circle
                        cx={pt.x}
                        cy={pt.y}
                        r={radius}
                        fill={st.fill}
                        fillOpacity={isSel ? 0.96 : 0.8}
                        stroke={isSel ? 'var(--text-primary)' : '#FFFFFF'}
                        strokeWidth={isSel ? 2.4 : 1.1}
                      />
                      <text
                        x={pt.x}
                        y={pt.y + radius + 12}
                        textAnchor="middle"
                        className="text-[11px] font-semibold fill-ink"
                      >
                        {label}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>

            <div className="flex flex-wrap gap-1.5 max-h-24 overflow-y-auto">
              {filteredData.filteredNodes.slice(0, 40).map((n) => {
                const st = ENTITY_COLORS[n.entityType] || ENTITY_COLORS.CONCEPT;
                const isSel = activeNode?.id === n.id;
                return (
                  <button
                    key={n.id}
                    type="button"
                    onClick={() => setSelectedNodeId(n.id)}
                    className={`px-2 py-0.5 rounded-md border text-[11.5px] font-medium transition-colors ${st.badge} ${
                      isSel ? 'ring-1 ring-brand/50' : ''
                    }`}
                  >
                    {n.label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Evidence Provenance Inspector */}
          <div className="lg:col-span-4 surface-panel rounded-xl p-4 space-y-3.5">
            {activeNode ? (
              <>
                <div className="space-y-1.5 border-b border-borderSubtle pb-3">
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`text-[11px] font-semibold px-2 py-0.5 rounded border ${
                        (ENTITY_COLORS[activeNode.entityType] || ENTITY_COLORS.CONCEPT).badge
                      }`}
                    >
                      {(ENTITY_COLORS[activeNode.entityType] || ENTITY_COLORS.CONCEPT).label}
                    </span>
                    <span className="text-[11px] font-mono text-inkMuted">
                      Freq: {activeNode.frequency}
                    </span>
                  </div>
                  <h3 className="card-title">{activeNode.label}</h3>
                  <div className="flex items-center justify-between gap-2 text-xs text-inkMuted">
                    <span className="inline-flex items-center gap-1 truncate">
                      <FileText size={12} className="text-brand flex-shrink-0" />
                      <span className="truncate">{activeNode.documentName}</span>
                    </span>
                    {activeNode.pageNumber && (
                      <span className="font-mono whitespace-nowrap">p.{activeNode.pageNumber}</span>
                    )}
                  </div>
                </div>

                {activeNode.evidenceSnippet && (
                  <div className="p-2.5 rounded-lg surface-muted text-xs space-y-1">
                    <span className="text-[11px] font-semibold text-inkMuted block">
                      Source Evidence Snippet
                    </span>
                    <p className="text-inkSecondary italic leading-relaxed line-clamp-4">
                      "{activeNode.evidenceSnippet}"
                    </p>
                  </div>
                )}

                <div className="space-y-1.5 max-h-48 overflow-y-auto">
                  <span className="text-[11.5px] font-semibold text-inkMuted block">
                    Verified Relationships ({activeNodeEdges.length})
                  </span>
                  {activeNodeEdges.length === 0 ? (
                    <p className="text-xs text-inkMuted">No explicit sentence-level edges recorded.</p>
                  ) : (
                    activeNodeEdges.slice(0, 12).map((ed) => (
                      <div
                        key={ed.id}
                        className={`p-2 rounded-lg border text-[11.5px] space-y-1 ${
                          ed.isCrossDocument
                            ? 'bg-brand/8 border-brand/30'
                            : 'surface-muted border-borderSubtle'
                        }`}
                      >
                        <div className="flex items-center gap-1.5 flex-wrap font-medium text-ink">
                          <span>{ed.direction === 'out' ? activeNode.label : ed.otherLabel}</span>
                          <ArrowRight size={11} className="text-brand flex-shrink-0" />
                          <span className="font-mono text-[10.5px] px-1.5 py-0.5 rounded bg-surface border border-borderSubtle text-brand">
                            {ed.relationship}
                          </span>
                          <ArrowRight size={11} className="text-brand flex-shrink-0" />
                          <span>{ed.direction === 'out' ? ed.otherLabel : activeNode.label}</span>
                        </div>
                        <p className="text-[11px] text-inkMuted italic line-clamp-2">
                          "{ed.evidenceSnippet}"
                        </p>
                      </div>
                    ))
                  )}
                </div>

                <button
                  type="button"
                  onClick={() =>
                    navigate(
                      `/documents/${activeNode.documentId}?page=${activeNode.pageNumber || 1}`
                    )
                  }
                  className="w-full inline-flex items-center justify-center gap-1.5 py-2 px-3 rounded-lg btn-primary text-xs font-semibold"
                >
                  <ExternalLink size={13} />
                  <span>Inspect Source Document</span>
                </button>
              </>
            ) : (
              <p className="text-xs text-inkMuted text-center py-8">
                Select any entity node to inspect its source document, page, and verified relationships.
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
