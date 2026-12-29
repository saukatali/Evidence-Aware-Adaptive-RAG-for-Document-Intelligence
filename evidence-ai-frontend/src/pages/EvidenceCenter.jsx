import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ShieldCheck,
  Search,
  Filter,
  ExternalLink,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  HelpCircle,
  ArrowRight,
  Info,
  Link2,
  Sparkles,
  Download,
  GitMerge,
  Network,
  GitCompare,
} from 'lucide-react';
import { evidenceService } from '../services/evidenceService';
import { documentService } from '../services/documentService';
import { researchService } from '../services/researchService';
import { exportService } from '../services/exportService';
import { VERIFICATION_STATUSES, countEvidenceByStatus } from '../utils/evidenceStatus';
import EvidenceBadge from '../components/common/EvidenceBadge';
import EmptyState from '../components/common/EmptyState';
import CountUpNumber from '../components/motion/CountUpNumber';
import KnowledgeGraphExplorer from '../components/intelligence/KnowledgeGraphExplorer';
import VersionDiffPanel from '../components/intelligence/VersionDiffPanel';
import toast from 'react-hot-toast';

export default function EvidenceCenter() {
  const navigate = useNavigate();
  const [activeTab, setActiveTab] = useState('audit'); // 'audit' | 'compare'

  // Audit Registry State
  const [evidenceList, setEvidenceList] = useState([]);
  const [documents, setDocuments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [docFilter, setDocFilter] = useState('all');

  // Cross-Document Comparison State
  const [compareDocIds, setCompareDocIds] = useState([]);
  const [compareTopic, setCompareTopic] = useState('');
  const [comparing, setComparing] = useState(false);
  const [comparisonResult, setComparisonResult] = useState(null);

  const loadData = async () => {
    setLoading(true);
    try {
      const [evRes, docRes] = await Promise.all([
        evidenceService.getEvidence({
          search,
          status: statusFilter,
          documentId: docFilter,
        }),
        documentService.getDocuments(),
      ]);
      const docs = docRes.data || [];
      setEvidenceList(evRes.data || []);
      setDocuments(docs);
      if (compareDocIds.length === 0 && docs.length >= 2) {
        setCompareDocIds([docs[0].id, docs[1].id]);
      }
    } catch {
      toast.error('Failed to load evidence registry');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [search, statusFilter, docFilter]);

  const toggleCompareDoc = (id) => {
    setCompareDocIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const handleRunComparison = async (e) => {
    e?.preventDefault();
    if (compareDocIds.length < 2) {
      toast.error('Select at least 2 documents to run cross-document comparison.');
      return;
    }
    setComparing(true);
    try {
      const res = await researchService.compareDocuments({
        documentIds: compareDocIds,
        topic: compareTopic,
        mode: 'compare',
      });
      setComparisonResult(res?.data || null);
      toast.success('Cross-document comparison complete');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Comparison failed');
    } finally {
      setComparing(false);
    }
  };

  const statusCounts = countEvidenceByStatus(evidenceList);

  const statusCards = [
    {
      status: 'Supported',
      count: statusCounts.Supported,
      desc: 'Entailed by source text',
      icon: CheckCircle2,
      color: 'text-emerald-500',
    },
    {
      status: 'Partially Supported',
      count: statusCounts['Partially Supported'],
      desc: 'Incomplete entailment',
      icon: AlertTriangle,
      color: 'text-amber-500',
    },
    {
      status: 'Unsupported',
      count: statusCounts.Unsupported,
      desc: 'Extrapolated / missing',
      icon: XCircle,
      color: 'text-rose-500',
    },
    {
      status: 'Conflicting',
      count: statusCounts.Conflicting,
      desc: 'Corpus contradiction',
      icon: HelpCircle,
      color: 'text-orange-500',
    },
  ];

  const getLeftAccent = (status) => {
    const normalized = (status || '').toLowerCase();
    if (normalized === 'supported') return 'border-l-4 border-l-emerald-500';
    if (normalized === 'partially supported') return 'border-l-4 border-l-amber-500';
    if (normalized === 'unsupported') return 'border-l-4 border-l-rose-500';
    if (normalized === 'conflicting') return 'border-l-4 border-l-orange-500';
    return '';
  };

  return (
    <div className="space-y-6 pb-8 content-bricolage">
      {/* Header & Sub-Workspace Tabs */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="page-title">
            Evidence Verification
          </h1>
          <p className="page-intro">
            Verify claim provenance, audit entailment labels, and compare evidence across multiple documents.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center p-1 surface-muted rounded-lg border border-borderSubtle">
            <button
              type="button"
              onClick={() => setActiveTab('audit')}
              className={`px-3 py-1.5 rounded-md text-xs font-semibold flex items-center gap-1.5 ${
                activeTab === 'audit' ? 'btn-primary' : 'text-inkMuted hover:text-ink'
              }`}
            >
              <ShieldCheck size={14} />
              <span>Evidence Audit</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('compare')}
              className={`px-3 py-1.5 rounded-md text-xs font-semibold flex items-center gap-1.5 ${
                activeTab === 'compare' ? 'btn-primary' : 'text-inkMuted hover:text-ink'
              }`}
            >
              <GitMerge size={14} />
              <span>Cross-Doc Compare</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('graph')}
              className={`px-3 py-1.5 rounded-md text-xs font-semibold flex items-center gap-1.5 ${
                activeTab === 'graph' ? 'btn-primary' : 'text-inkMuted hover:text-ink'
              }`}
            >
              <Network size={14} />
              <span>Knowledge Graph</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('diff')}
              className={`px-3 py-1.5 rounded-md text-xs font-semibold flex items-center gap-1.5 ${
                activeTab === 'diff' ? 'btn-primary' : 'text-inkMuted hover:text-ink'
              }`}
            >
              <GitCompare size={14} />
              <span>Version Diff</span>
            </button>
          </div>

          <button
            type="button"
            onClick={() => navigate('/assistant')}
            className="hidden sm:inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg btn-secondary text-xs font-semibold"
          >
            <span>AI Assistant</span>
            <ArrowRight size={13} />
          </button>
        </div>
      </div>

      {activeTab === 'graph' ? (
        <KnowledgeGraphExplorer />
      ) : activeTab === 'diff' ? (
        <VersionDiffPanel documents={documents} />
      ) : activeTab === 'audit' ? (
        <>
          {/* 4 Canonical Verification Status Cards */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3.5">
            {statusCards.map((item) => {
              const Icon = item.icon;
              const isActive = statusFilter === item.status;
              return (
                <div
                  key={item.status}
                  onClick={() => setStatusFilter(isActive ? 'all' : item.status)}
                  className={`p-4 rounded-xl border cursor-pointer transition-colors ${
                    isActive
                      ? 'border-brand bg-brand/10'
                      : 'surface-panel surface-interactive'
                  }`}
                >
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="text-xs font-semibold text-inkSecondary">{item.status}</span>
                    <Icon size={16} className={item.color} />
                  </div>
                  <div className="text-2xl sm:text-3xl font-semibold tracking-tight text-ink num-tabular">
                    {loading ? '—' : <CountUpNumber value={item.count} duration={500} />}
                  </div>
                  <span className="text-[12px] text-inkMuted">{item.desc}</span>
                </div>
              );
            })}
          </div>

          {/* Search & Filters */}
          <div className="surface-panel rounded-xl p-4 space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="relative flex-1 max-w-md">
                <Search size={14} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-inkMuted" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search claims, passages, or document titles..."
                  className="w-full pl-9 pr-4 py-2 text-xs rounded-lg input-field"
                />
              </div>

              <div className="flex items-center gap-2 flex-wrap">
                <select
                  value={docFilter}
                  onChange={(e) => setDocFilter(e.target.value)}
                  className="input-field text-xs font-semibold py-1.5 px-3 rounded-lg max-w-[200px]"
                >
                  <option value="all">All Documents</option>
                  {documents.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </select>

                <button
                  type="button"
                  onClick={() =>
                    exportService
                      .downloadReport({
                        reportType: 'evidence_audit',
                        format: 'pdf',
                        statusFilter,
                        documentId: docFilter,
                      })
                      .then((fn) => toast.success(`Exported ${fn}`))
                      .catch(() => toast.error('Export failed'))
                  }
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg btn-secondary text-xs font-semibold"
                >
                  <Download size={13} />
                  <span>Export PDF</span>
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1.5 pt-2.5 border-t border-borderSubtle text-xs">
              <span className="text-inkMuted font-semibold mr-1 flex items-center gap-1">
                <Filter size={12} /> Status:
              </span>
              {['all', ...VERIFICATION_STATUSES].map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setStatusFilter(st)}
                  className={`px-2.5 py-1 rounded-md font-medium text-[12px] ${
                    statusFilter === st ? 'btn-primary' : 'btn-secondary'
                  }`}
                >
                  {st === 'all' ? 'All' : st}
                </button>
              ))}
            </div>
          </div>

          <div className="p-3.5 rounded-xl bg-brand/8 border border-brand/20 flex items-start gap-2.5 text-xs text-inkSecondary">
            <Info size={15} className="text-brand flex-shrink-0 mt-0.5" />
            <span>
              <strong>Verification Integrity:</strong> Retrieval similarity measures vector proximity,
              while verification statuses represent claim-level evaluation against unedited source passages.
            </span>
          </div>

          {loading ? (
            <div className="relative overflow-hidden surface-panel rounded-xl p-10 text-center space-y-3">
              <div
                aria-hidden="true"
                className="pointer-events-none absolute inset-x-0 top-0 h-12 bg-gradient-to-b from-transparent via-brand/20 to-transparent animate-scan-sweep"
              />
              <Sparkles size={22} className="mx-auto text-brand animate-spin" />
              <p className="text-sm font-semibold text-ink">
                Auditing persisted claim-to-passage records...
              </p>
            </div>
          ) : evidenceList.length === 0 ? (
            <EmptyState
              title="No evidence entries match criteria"
              description="Reset filters or ask questions in the AI Assistant to log verified citations."
            />
          ) : (
            <div className="space-y-3.5">
              {evidenceList.map((ev) => {
                const locText =
                  typeof ev.page === 'string' && ev.page.startsWith('Sheet:')
                    ? ev.page
                    : typeof ev.page === 'string' && ev.page.startsWith('Slide')
                      ? ev.page
                    : ev.sheetName
                      ? `Sheet: ${ev.sheetName}`
                      : `Page ${ev.page}`;

                return (
                  <div
                    key={ev.id}
                    className={`surface-panel rounded-xl p-5 space-y-4 ${getLeftAccent(ev.status)}`}
                  >
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-borderSubtle pb-3">
                      <div className="flex items-center gap-2.5 flex-wrap">
                        <span className="font-mono text-xs font-bold text-brand">
                          Citation {ev.citationRef}
                        </span>
                        <span className="text-xs font-semibold text-ink">{ev.documentName}</span>
                        <span className="text-inkMuted">•</span>
                        <span className="font-mono text-xs font-semibold text-inkSecondary">
                          {locText}
                        </span>
                      </div>

                      <div className="flex items-center gap-3">
                        <span className="text-[12px] font-mono text-inkMuted">
                          Relevance: <strong className="text-ink">{((ev.relevanceScore || 0) * 100).toFixed(1)}%</strong>
                        </span>
                        <EvidenceBadge status={ev.status} />
                      </div>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-11 gap-3 items-stretch">
                      <div className="md:col-span-5 p-3.5 rounded-lg surface-muted space-y-1">
                        <span className="text-[12px] font-semibold text-inkMuted block">
                          Generated Claim
                        </span>
                        <p className="text-xs text-ink font-medium leading-relaxed">"{ev.claim}"</p>
                      </div>

                      <div className="md:col-span-1 flex items-center justify-center">
                        <div className="w-7 h-7 rounded-full surface-muted border border-borderSubtle text-brand flex items-center justify-center">
                          <Link2 size={13} />
                        </div>
                      </div>

                      <div className="md:col-span-5 p-3.5 rounded-lg bg-emerald-500/8 border border-emerald-500/20 space-y-1">
                        <span className="text-[12px] font-semibold text-emerald-600 dark:text-emerald-400 block">
                          Source Passage ({locText})
                        </span>
                        <p className="text-xs text-inkSecondary italic leading-relaxed">
                          "{ev.passage}"
                        </p>
                      </div>
                    </div>

                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pt-1 text-xs">
                      <span className="text-[12px] font-mono text-inkMuted">
                        Verified Date: {ev.verifiedDate || 'Logged'}
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          const navPage =
                            Number.isFinite(Number(ev.slideNumber)) && Number(ev.slideNumber) >= 1
                              ? Number(ev.slideNumber)
                              : Number.isFinite(Number(ev.pageNumber)) && Number(ev.pageNumber) >= 1
                                ? Number(ev.pageNumber)
                                : Number.isFinite(Number(ev.page)) && Number(ev.page) >= 1
                                  ? Number(ev.page)
                                  : 1;
                          const params = new URLSearchParams({
                            page: String(navPage),
                            citation: ev.citationRef || '[1]',
                          });
                          const sheet =
                            ev.sheetName ||
                            (typeof ev.page === 'string' && ev.page.startsWith('Sheet:')
                              ? ev.page.replace(/^Sheet:\s*/i, '').trim()
                              : '');
                          if (sheet) params.set('sheet', sheet);
                          if (ev.isSlide || ev.slideNumber) params.set('slide', String(ev.slideNumber || navPage));
                          if (ev.elementId) params.set('element', ev.elementId);
                          navigate(`/documents/${ev.documentId}?${params.toString()}`);
                        }}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg btn-secondary text-xs font-semibold"
                      >
                        <ExternalLink size={13} />
                        <span>Inspect in Document Viewer</span>
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      ) : (
        /* TAB 2: CROSS-DOCUMENT COMPARISON LAB */
        <div className="space-y-6">
          <form onSubmit={handleRunComparison} className="surface-panel rounded-xl p-5 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <h2 className="card-title">
                  Cross-Document Evidence Comparison
                </h2>
                <p className="text-sm text-inkMuted mt-0.5">
                  Select 2 or more indexed documents to identify corroborated claims, gaps, and contradictions.
                </p>
              </div>
              <button
                type="submit"
                disabled={comparing || compareDocIds.length < 2}
                className="px-4 py-2 rounded-lg btn-primary text-xs font-semibold disabled:opacity-45 self-start sm:self-auto"
              >
                {comparing ? 'Comparing Documents...' : `Run Comparison (${compareDocIds.length})`}
              </button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
              {documents.map((d) => {
                const selected = compareDocIds.includes(d.id);
                return (
                  <label
                    key={d.id}
                    className={`flex items-center gap-2.5 p-2.5 rounded-lg border cursor-pointer text-xs transition-colors ${
                      selected
                        ? 'border-brand bg-brand/10'
                        : 'border-borderSubtle surface-muted'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={selected}
                      onChange={() => toggleCompareDoc(d.id)}
                      className="rounded border-borderStrong"
                    />
                    <span className="font-medium text-ink truncate">{d.name}</span>
                  </label>
                );
              })}
            </div>

            <input
              type="text"
              value={compareTopic}
              onChange={(e) => setCompareTopic(e.target.value)}
              placeholder="Optional research topic or hypothesis (e.g. retrieval latency, evaluation metrics, architecture)..."
              className="w-full px-3.5 py-2 rounded-lg input-field text-xs"
            />
          </form>

          {comparisonResult && (
            <div className="space-y-5">
              {/* Summary & Export Bar */}
              <div className="surface-panel rounded-xl p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <span className="font-mono text-xs font-bold text-brand bg-brand/12 px-2.5 py-1 rounded-md">
                      Coverage: {comparisonResult.coverageScore}%
                    </span>
                    <span className="font-mono text-xs font-semibold text-inkMuted">
                      {comparisonResult.agreements?.length || 0} Alignments •{' '}
                      {comparisonResult.contradictions?.length || 0} Contradictions •{' '}
                      {comparisonResult.gaps?.length || 0} Gaps
                    </span>
                  </div>

                  <button
                    type="button"
                    onClick={() =>
                      exportService
                        .downloadReport({
                          reportType: 'research_compare',
                          format: 'docx',
                          documentIds: compareDocIds,
                          topic: comparisonResult.topic,
                        })
                        .then((fn) => toast.success(`Exported ${fn}`))
                        .catch(() => toast.error('Export failed'))
                    }
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg btn-secondary text-xs font-semibold"
                  >
                    <Download size={13} />
                    <span>Export Comparison DOCX</span>
                  </button>
                </div>

                <p className="text-xs sm:text-[13px] text-inkSecondary leading-relaxed whitespace-pre-line p-3.5 rounded-lg surface-muted">
                  {comparisonResult.synthesis}
                </p>
              </div>

              {/* Contradictions & Agreements */}
              {(comparisonResult.contradictions?.length > 0 ||
                comparisonResult.agreements?.length > 0) && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="surface-panel rounded-xl p-4 space-y-2.5">
                    <h3 className="text-[13px] font-semibold text-emerald-500">
                      Corroborated Alignments ({comparisonResult.agreements?.length || 0})
                    </h3>
                    {comparisonResult.agreements?.length === 0 ? (
                      <p className="text-xs text-inkMuted">No overlapping alignments above threshold.</p>
                    ) : (
                      comparisonResult.agreements.map((ag, idx) => (
                        <div key={idx} className="p-3 rounded-lg surface-muted text-xs space-y-1">
                          <p className="font-semibold text-ink">
                            {ag.docA} ↔ {ag.docB}
                          </p>
                          <p className="text-[12px] text-inkMuted">
                            Shared terms: {ag.sharedTerms?.join(', ')}
                          </p>
                        </div>
                      ))
                    )}
                  </div>

                  <div className="surface-panel rounded-xl p-4 space-y-2.5">
                    <h3 className="text-[13px] font-semibold text-orange-500">
                      Potential Contradictions ({comparisonResult.contradictions?.length || 0})
                    </h3>
                    {comparisonResult.contradictions?.length === 0 ? (
                      <p className="text-xs text-inkMuted">
                        No polarity or factual contradictions flagged for this topic.
                      </p>
                    ) : (
                      comparisonResult.contradictions.map((c, idx) => (
                        <div
                          key={idx}
                          className="p-3 rounded-lg bg-orange-500/10 border border-orange-500/25 text-xs space-y-1.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <p className="font-semibold text-ink">
                              {c.docA} vs {c.docB}
                            </p>
                            {c.confidence != null && (
                              <span className="font-mono text-[10.5px] px-1.5 py-0.5 rounded bg-orange-500/15 text-orange-600 dark:text-orange-400">
                                {Math.round(c.confidence * 100)}%
                              </span>
                            )}
                          </div>
                          <p className="text-[12px] text-inkSecondary">{c.explanation}</p>
                          {c.docASnippet && (
                            <p className="text-[11px] text-inkMuted italic">
                              • {c.docA}{c.pageA ? ` (p.${c.pageA})` : ''}: "{c.docASnippet}"
                            </p>
                          )}
                          {c.docBSnippet && (
                            <p className="text-[11px] text-inkMuted italic">
                              • {c.docB}{c.pageB ? ` (p.${c.pageB})` : ''}: "{c.docBSnippet}"
                            </p>
                          )}
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}

              {/* Common Themes & Unique Topics */}
              {(comparisonResult.commonThemes?.length > 0 ||
                (comparisonResult.uniqueTopics &&
                  Object.keys(comparisonResult.uniqueTopics).length > 0)) && (
                <div className="surface-panel rounded-xl p-4 space-y-3">
                  {comparisonResult.commonThemes?.length > 0 && (
                    <div className="space-y-2">
                      <h3 className="text-[13px] font-semibold text-ink">
                        Common Themes Across Documents ({comparisonResult.commonThemes.length})
                      </h3>
                      <div className="flex flex-wrap gap-1.5">
                        {comparisonResult.commonThemes.map((th, ti) => (
                          <span
                            key={ti}
                            className="px-2.5 py-1 rounded-full bg-brand/10 border border-brand/25 text-brand text-[11.5px] font-medium"
                          >
                            {th.theme} ({th.documentCount})
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                  {comparisonResult.uniqueTopics && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
                      {Object.entries(comparisonResult.uniqueTopics).map(([dName, topics]) =>
                        topics?.length ? (
                          <div key={dName} className="p-3 rounded-lg surface-muted space-y-1.5 text-xs">
                            <p className="font-semibold text-ink truncate">Unique to {dName}</p>
                            <div className="flex flex-wrap gap-1">
                              {topics.map((t, idx) => (
                                <span
                                  key={idx}
                                  className="px-2 py-0.5 rounded bg-surface border border-borderSubtle text-[11px] text-inkSecondary"
                                >
                                  {t}
                                </span>
                              ))}
                            </div>
                          </div>
                        ) : null
                      )}
                    </div>
                  )}
                </div>
              )}

              {/* Per-Document Evidence Cards */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {comparisonResult.documentFindings?.map((df) => (
                  <div key={df.documentId} className="surface-panel rounded-xl p-4 space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <h4 className="text-[15px] font-semibold text-ink truncate">{df.documentName}</h4>
                      <span className="text-[12px] font-mono font-semibold text-inkSecondary">
                        {df.coverageStatus}
                      </span>
                    </div>
                    <p className="text-xs text-inkSecondary leading-relaxed p-3 rounded-lg surface-muted">
                      {df.topSnippet || 'No relevant excerpt found in this document.'}
                    </p>
                    {df.passages?.[0] && (
                      <button
                        type="button"
                        onClick={() =>
                          navigate(
                            `/documents/${df.documentId}?page=${df.passages[0].pageNumber || 1}${
                              df.passages[0].sheetName
                                ? `&sheet=${encodeURIComponent(df.passages[0].sheetName)}`
                                : ''
                            }`
                          )
                        }
                        className="text-xs font-semibold text-brand hover:underline inline-flex items-center gap-1"
                      >
                        <ExternalLink size={12} />
                        <span>Open in Viewer</span>
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
