import { useState, useEffect } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Search, FileText, ShieldCheck, BookOpen, ExternalLink, MessageSquare } from 'lucide-react';
import { searchService } from '../services/searchService';
import { documentService } from '../services/documentService';
import StatusBadge from '../components/common/StatusBadge';
import EvidenceBadge from '../components/common/EvidenceBadge';
import EmptyState from '../components/common/EmptyState';
import LoadingSpinner from '../components/common/LoadingSpinner';
import toast from 'react-hot-toast';

export default function GlobalSearch() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialQuery = searchParams.get('q') || '';

  const [query, setQuery] = useState(initialQuery);
  const [mode, setMode] = useState('hybrid'); // hybrid | semantic | keyword
  const [scope, setScope] = useState('all'); // all | documents | passages | evidence
  const [fileType, setFileType] = useState('all');
  const [docId, setDocId] = useState('all');

  const [documentsList, setDocumentsList] = useState([]);
  const [results, setResults] = useState({ documents: [], passages: [], evidence: [] });
  const [loading, setLoading] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);

  useEffect(() => {
    documentService
      .getDocuments()
      .then((res) => setDocumentsList(res?.data || []))
      .catch(() => {});
  }, []);

  const executeSearch = async (targetQ) => {
    const q = (targetQ ?? query).trim();
    if (!q) {
      setResults({ documents: [], passages: [], evidence: [] });
      setHasSearched(false);
      return;
    }

    setLoading(true);
    setHasSearched(true);
    try {
      const res = await searchService.globalSearch({
        q,
        mode,
        type: fileType,
        documentId: docId,
        scope,
        limit: 15,
      });
      setResults(res?.data || { documents: [], passages: [], evidence: [] });
    } catch {
      toast.error('Global search failed');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const paramQ = searchParams.get('q') || '';
    if (paramQ) {
      setQuery(paramQ);
      executeSearch(paramQ);
    }
  }, [searchParams]);

  useEffect(() => {
    if (hasSearched && query.trim()) {
      executeSearch(query);
    }
  }, [mode, scope, fileType, docId]);

  const handleSubmit = (e) => {
    e.preventDefault();
    const q = query.trim();
    if (!q) return;
    setSearchParams({ q });
    executeSearch(q);
  };

  const totalHits =
    (results.documents?.length || 0) +
    (results.passages?.length || 0) +
    (results.evidence?.length || 0);

  return (
    <div className="space-y-6 pb-8">
      <div>
        <h1 className="page-title">
          Global Search
        </h1>
        <p className="page-intro">
          Hybrid semantic and keyword search across your documents, passages, and verified citations.
        </p>
      </div>

      {/* Search Form & Strategy Bar */}
      <div className="surface-panel rounded-xl p-4 sm:p-5 space-y-4">
        <form onSubmit={handleSubmit} className="flex flex-col sm:flex-row gap-2.5">
          <div className="relative flex-1">
            <Search size={16} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-inkMuted" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search keywords, concepts, document titles, or evidence claims..."
              className="w-full pl-10 pr-4 py-2.5 rounded-lg input-field text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={!query.trim() || loading}
            className="px-5 py-2.5 rounded-lg btn-primary text-xs font-semibold disabled:opacity-40"
          >
            {loading ? 'Searching...' : 'Run Search'}
          </button>
        </form>

        <div className="flex flex-wrap items-center gap-3 pt-2 border-t border-borderSubtle text-xs">
          <div className="flex items-center gap-1.5">
            <span className="text-inkMuted font-semibold">Engine:</span>
            {[
              { id: 'hybrid', label: 'Hybrid RRF' },
              { id: 'semantic', label: 'Semantic Vector' },
              { id: 'keyword', label: 'BM25 Keyword' },
            ].map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => setMode(m.id)}
                className={`px-2.5 py-1 rounded-md font-semibold text-[12px] ${
                  mode === m.id ? 'btn-primary' : 'btn-secondary'
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1.5">
            <span className="text-inkMuted font-semibold">Scope:</span>
            <select
              value={scope}
              onChange={(e) => setScope(e.target.value)}
              className="input-field rounded-md px-2.5 py-1 text-xs font-medium"
            >
              <option value="all">All Entities</option>
              <option value="documents">Documents Only</option>
              <option value="passages">Passages Only</option>
              <option value="evidence">Verified Evidence Only</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <span className="text-inkMuted font-semibold">Format:</span>
            <select
              value={fileType}
              onChange={(e) => setFileType(e.target.value)}
              className="input-field rounded-md px-2.5 py-1 text-xs font-medium"
            >
              <option value="all">All Formats</option>
              <option value="pdf">PDF</option>
              <option value="docx">DOCX</option>
              <option value="pptx">PPTX</option>
              <option value="xlsx">XLSX</option>
              <option value="txt">TXT</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <span className="text-inkMuted font-semibold">Document:</span>
            <select
              value={docId}
              onChange={(e) => setDocId(e.target.value)}
              className="input-field rounded-md px-2.5 py-1 text-xs font-medium max-w-[180px]"
            >
              <option value="all">All Documents</option>
              {documentsList.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {/* Results Area */}
      {loading ? (
        <LoadingSpinner size="lg" text="Searching documents and indexed passages..." />
      ) : !hasSearched ? (
        <EmptyState
          icon={Search}
          title="Search your entire workspace"
          titleClassName="font-content"
          description="Enter keywords, acronyms, or semantic questions to surface matching documents, ranked passages, and cited evidence."
        />
      ) : totalHits === 0 ? (
        <EmptyState
          title={`No matches found for "${query}"`}
          description="Try broadening your filters or switching to Hybrid search mode."
        />
      ) : (
        <div className="space-y-6">
          {/* Matching Documents */}
          {results.documents?.length > 0 && (
            <section className="space-y-3">
              <h2 className="text-[13px] font-semibold text-inkSecondary flex items-center gap-1.5">
                <FileText size={13} className="text-brand" />
                Matching Documents ({results.documents.length})
              </h2>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
                {results.documents.map((doc) => (
                  <div
                    key={doc.id}
                    onClick={() => navigate(`/documents/${doc.id}`)}
                    className="surface-panel surface-interactive rounded-xl p-4 cursor-pointer space-y-2.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[12px] font-bold uppercase text-brand">
                        {doc.type}
                      </span>
                      <StatusBadge status={doc.status} />
                    </div>
                    <h3 className="text-[15px] font-semibold text-ink truncate">{doc.name}</h3>
                    <p className="text-xs text-inkMuted line-clamp-2">{doc.summary}</p>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Matching Semantic / Keyword Passages */}
          {results.passages?.length > 0 && (
            <section className="space-y-3">
              <h2 className="text-[13px] font-semibold text-inkSecondary flex items-center gap-1.5">
                <BookOpen size={13} className="text-inkSecondary" />
                Ranked Passage Hits ({results.passages.length})
              </h2>
              <div className="space-y-3">
                {results.passages.map((p) => (
                  <div key={p.chunkId} className="surface-panel rounded-xl p-4 space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 text-xs">
                        <span className="font-bold text-ink">{p.documentName}</span>
                        <span className="text-inkMuted">•</span>
                        <span className="font-mono text-brand font-semibold">
                          {typeof p.page === 'string' && p.page.startsWith('Sheet:')
                            ? p.page
                            : `Page ${p.pageNumber || p.page}`}
                        </span>
                      </div>
                      <span className="font-mono text-[12px] font-semibold text-inkSecondary">
                        Score: {(p.score * 100).toFixed(1)}%
                      </span>
                    </div>

                    <p className="text-xs text-inkSecondary leading-relaxed p-3 rounded-lg surface-muted">
                      "{p.snippet}"
                    </p>

                    <div className="flex items-center justify-end gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          navigate(
                            `/assistant?docId=${encodeURIComponent(p.documentId)}&prompt=${encodeURIComponent(`Explain details on: ${query}`)}`
                          )
                        }
                        className="px-2.5 py-1.5 rounded-lg btn-secondary text-[12px] font-semibold flex items-center gap-1"
                      >
                        <MessageSquare size={12} />
                        <span>Ask AI</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          const params = new URLSearchParams({
                            page: String(p.pageNumber || 1),
                          });
                          if (p.sheetName) params.set('sheet', p.sheetName);
                          if (p.slideNumber) params.set('slide', String(p.slideNumber));
                          if (p.elementId) params.set('element', p.elementId);
                          navigate(`/documents/${p.documentId}?${params.toString()}`);
                        }}
                        className="px-2.5 py-1.5 rounded-lg btn-primary text-[12px] font-semibold flex items-center gap-1"
                      >
                        <ExternalLink size={12} />
                        <span>Open Location</span>
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Matching Verified Citations */}
          {results.evidence?.length > 0 && (
            <section className="space-y-3">
              <h2 className="text-[13px] font-semibold text-inkSecondary flex items-center gap-1.5">
                <ShieldCheck size={13} className="text-emerald-500" />
                Verified Evidence Citations ({results.evidence.length})
              </h2>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                {results.evidence.map((ev) => (
                  <div
                    key={ev.id}
                    onClick={() => navigate('/evidence')}
                    className="surface-panel surface-interactive rounded-xl p-4 cursor-pointer space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-bold text-brand">
                        {ev.citationRef} • {ev.documentName}
                      </span>
                      <EvidenceBadge status={ev.status} size="sm" />
                    </div>
                    <p className="text-sm font-medium text-ink line-clamp-2">"{ev.claim}"</p>
                    <p className="text-xs text-inkMuted line-clamp-2 italic">"{ev.passage}"</p>
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
}

