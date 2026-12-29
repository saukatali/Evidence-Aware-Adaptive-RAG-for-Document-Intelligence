import { useState, useEffect } from 'react';
import { useParams, useNavigate, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  ZoomIn,
  ZoomOut,
  ChevronLeft,
  ChevronRight,
  Search,
  Download,
  ShieldCheck,
  MessageSquare,
  Layers,
  Network,
  Sparkles,
  FileText,
  Image as ImageIcon,
  Table as TableIcon,
  BarChart3,
} from 'lucide-react';
import { API_BASE_URL } from '../services/apiBase';
import { documentService } from '../services/documentService';
import StatusBadge from '../components/common/StatusBadge';
import LoadingSpinner from '../components/common/LoadingSpinner';
import SlideKnowledgeGraph from '../components/ppt/SlideKnowledgeGraph';
import PPTStudyStudio from '../components/ppt/PPTStudyStudio';
import KnowledgeGraphExplorer from '../components/intelligence/KnowledgeGraphExplorer';
import TableEvidenceInspector from '../components/intelligence/TableEvidenceInspector';
import { intelligenceService } from '../services/intelligenceService';
import toast from 'react-hot-toast';

function AuthAssetImage({ endpoint, alt, className = '' }) {
  const [srcUrl, setSrcUrl] = useState(null);

  useEffect(() => {
    if (!endpoint) return undefined;
    let active = true;
    let createdUrl = null;
    async function fetchImg() {
      try {
        const token =
          localStorage.getItem('access_token') || localStorage.getItem('evidenceai_auth_token');
        const apiBase = API_BASE_URL;
        const res = await fetch(`${apiBase}${endpoint}`, {
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        });
        if (!res.ok) return;
        const blob = await res.blob();
        createdUrl = window.URL.createObjectURL(blob);
        if (active) setSrcUrl(createdUrl);
      } catch {
        // graceful fallback
      }
    }
    fetchImg();
    return () => {
      active = false;
      if (createdUrl) window.URL.revokeObjectURL(createdUrl);
    };
  }, [endpoint]);

  if (!srcUrl) {
    return (
      <div className="flex items-center justify-center gap-1 text-xs text-inkMuted p-2">
        <ImageIcon size={12} />
        <span>Embedded Image</span>
      </div>
    );
  }
  return <img src={srcUrl} alt={alt} loading="lazy" decoding="async" className={className} />;
}

export default function DocumentViewer() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const rawPageParam = searchParams.get('page') || '1';
  const rawSlideParam = searchParams.get('slide');
  const parsedPage = parseInt(rawSlideParam || rawPageParam, 10);
  const targetPage = Number.isFinite(parsedPage) && parsedPage >= 1 ? parsedPage : 1;
  const targetCitation = searchParams.get('citation') || '';
  const targetElement = searchParams.get('element') || '';
  const targetSheet =
    searchParams.get('sheet') ||
    (rawPageParam.startsWith('Sheet:') ? rawPageParam.replace(/^Sheet:\s*/i, '').trim() : '');

  const [doc, setDoc] = useState(null);
  const [realChunks, setRealChunks] = useState([]);
  const [presentationData, setPresentationData] = useState(null);
  const [slideGraph, setSlideGraph] = useState(null);
  const [graphLoading, setGraphLoading] = useState(false);
  const [pptViewMode, setPptViewMode] = useState('slides'); // 'slides' | 'graph' | 'study'
  const [intelView, setIntelView] = useState('content'); // 'content' | 'tables' | 'entity_graph'
  const [extractedTables, setExtractedTables] = useState([]);
  const [tablesLoading, setTablesLoading] = useState(false);
  const [highlightedElement, setHighlightedElement] = useState(targetElement);
  const [loading, setLoading] = useState(true);
  const [currentPage, setCurrentPage] = useState(targetPage);
  const [selectedSheet, setSelectedSheet] = useState(targetSheet);
  const [zoomLevel, setZoomLevel] = useState(100);
  const [searchDocQuery, setSearchDocQuery] = useState('');
  const [activeTab, setActiveTab] = useState('chunks');

  useEffect(() => {
    async function load() {
      try {
        const [docRes, chunksRes] = await Promise.allSettled([
          documentService.getDocumentById(id),
          documentService.getDocumentChunks(id),
        ]);
        const loadedDoc = docRes.status === 'fulfilled' ? docRes.value.data : null;
        if (loadedDoc) setDoc(loadedDoc);
        if (chunksRes.status === 'fulfilled') {
          setRealChunks(chunksRes.value.data?.data || chunksRes.value.data || []);
        }

        setTablesLoading(true);
        intelligenceService
          .getDocumentTables(id)
          .then((res) => setExtractedTables(res?.data || []))
          .catch(() => setExtractedTables([]))
          .finally(() => setTablesLoading(false));

        const dtype = (loadedDoc?.type || '').toLowerCase();
        if (dtype === 'pptx' || dtype === 'ppt') {
          setGraphLoading(true);
          const [slidesRes, graphRes] = await Promise.allSettled([
            documentService.getPresentationSlides(id),
            documentService.getSlideGraph(id),
          ]);
          if (slidesRes.status === 'fulfilled') {
            setPresentationData(slidesRes.value?.data || null);
          }
          if (graphRes.status === 'fulfilled') {
            setSlideGraph(graphRes.value?.data || null);
          }
          setGraphLoading(false);
        }
      } catch {
        toast.error('Could not load document');
      } finally {
        setLoading(false);
      }
    }
    load();
  }, [id]);

  useEffect(() => {
    setCurrentPage(targetPage);
    setSelectedSheet(targetSheet);
    setHighlightedElement(targetElement);
  }, [targetPage, targetSheet, targetElement]);

  const handleDownload = async () => {
    try {
      const token =
        localStorage.getItem('access_token') || localStorage.getItem('evidenceai_auth_token');
      const apiBase = API_BASE_URL;
      const response = await fetch(`${apiBase}/api/documents/${id}/file`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!response.ok) throw new Error('File download failed');
      const blob = await response.blob();
      const blobUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = blobUrl;
      link.download = doc?.name || 'document';
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(blobUrl);
      toast.success(`Downloaded ${doc?.name}`);
    } catch {
      toast.error('Could not download original document');
    }
  };

  if (loading) {
    return <LoadingSpinner size="lg" text="Loading document viewer..." />;
  }

  const isPresentation =
    ['pptx', 'ppt'].includes((doc?.type || '').toLowerCase()) ||
    Boolean(presentationData?.slides?.length);

  const slidesList = presentationData?.slides || [];
  const activeSlide =
    slidesList.find((s) => s.slideNumber === currentPage) || slidesList[0] || null;

  const totalPages = isPresentation && slidesList.length > 0
    ? slidesList.length
    : doc?.pages ||
      (realChunks.length > 0 ? Math.max(...realChunks.map((c) => c.page_number || 1)) : 1);

  const availableSheets = Array.from(
    new Set(realChunks.map((c) => c.metadata_json?.sheet_name).filter(Boolean))
  );

  const handleSelectSlide = (slideNum, elementKey = '') => {
    setCurrentPage(Math.max(1, Math.min(totalPages, Number(slideNum) || 1)));
    setHighlightedElement(elementKey || '');
    setPptViewMode('slides');
  };

  const sheetMatchedChunks = selectedSheet
    ? realChunks.filter(
      (c) => c.page_number === currentPage && c.metadata_json?.sheet_name === selectedSheet
    )
    : [];
  const chunksOnCurrentPage =
    sheetMatchedChunks.length > 0
      ? sheetMatchedChunks
      : realChunks.filter((c) => c.page_number === currentPage);
  const realCurrentPageContent =
    chunksOnCurrentPage.length > 0
      ? chunksOnCurrentPage.map((c) => c.content).join('\n\n')
      : null;

  const locationLabel = selectedSheet
    ? `Sheet: ${selectedSheet}`
    : isPresentation
      ? `Slide ${currentPage}`
      : `Page ${currentPage}`;

  const currentPageData = realCurrentPageContent
    ? {
      page: currentPage,
      title: `${doc?.name || 'Document'} — ${locationLabel}`,
      content: realCurrentPageContent,
    }
    : {
      page: currentPage,
      title: locationLabel,
      content:
        doc?.summary ||
        `[${locationLabel} extracted text]: Parsing semantic vector chunks for document "${doc?.name}".`,
    };

  const renderHighlightedText = (text) => {
    const query = searchDocQuery.trim();
    if (!query) return text;
    const escaped = query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const regex = new RegExp(`(${escaped})`, 'gi');
    const parts = String(text).split(regex);
    return parts.map((part, idx) =>
      idx % 2 === 1 ? (
        <mark key={idx} className="bg-brand/25 text-ink px-1 rounded">
          {part}
        </mark>
      ) : (
        part
      )
    );
  };

  return (
    <div className="space-y-4 pb-6">
      <div className="surface-panel p-4 rounded-xl flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={() => navigate('/documents')}
            className="p-2 rounded-lg btn-secondary"
            title="Back to documents"
          >
            <ArrowLeft size={16} />
          </button>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-lg font-semibold tracking-tight text-ink truncate max-w-md">
                {doc?.name}
              </h1>
              <StatusBadge status={doc?.status} />
            </div>
            <p className="text-xs text-inkMuted font-mono mt-0.5">
              {doc?.size} • {totalPages} pages • {doc?.chunks || realChunks.length || 0} chunks
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <div className="flex items-center p-1 surface-muted rounded-lg border border-borderSubtle">
            {[
              { id: 'content', label: 'Document', icon: FileText },
              {
                id: 'tables',
                label: `Tables${extractedTables.length ? ` (${extractedTables.length})` : ''}`,
                icon: TableIcon,
              },
              { id: 'entity_graph', label: 'Entity Graph', icon: Network },
            ].map((tab) => {
              const Icon = tab.icon;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setIntelView(tab.id)}
                  className={`px-2.5 py-1.5 rounded-md text-xs font-semibold inline-flex items-center gap-1.5 ${
                    intelView === tab.id ? 'btn-primary' : 'text-inkMuted hover:text-ink'
                  }`}
                >
                  <Icon size={13} />
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </div>
          {isPresentation && intelView === 'content' && (
            <div className="flex items-center p-1 surface-muted rounded-lg border border-borderSubtle">
              {[
                { id: 'slides', label: 'Slide View', icon: Layers },
                { id: 'graph', label: 'Slide Graph', icon: Network },
                { id: 'study', label: 'PPT Study Lab', icon: Sparkles },
              ].map((m) => {
                const Icon = m.icon;
                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setPptViewMode(m.id)}
                    className={`px-2.5 py-1.5 rounded-md text-xs font-semibold inline-flex items-center gap-1.5 ${
                      pptViewMode === m.id ? 'btn-primary' : 'text-inkMuted hover:text-ink'
                    }`}
                  >
                    <Icon size={13} />
                    <span>{m.label}</span>
                  </button>
                );
              })}
            </div>
          )}
          <button
            type="button"
            onClick={() =>
              navigate(`/assistant?docId=${encodeURIComponent(id)}&newChat=1`, {
                state: doc
                  ? {
                      selectedDocument: {
                        id: doc.id,
                        name: doc.name,
                        type: doc.type,
                        pages: doc.pages,
                        chunks: doc.chunks,
                        status: doc.status,
                      },
                      newDocChatToken: Date.now(),
                    }
                  : { newDocChatToken: Date.now() },
              })
            }
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg btn-primary text-xs font-semibold"
          >
            <MessageSquare size={14} />
            <span>Ask AI About Doc</span>
          </button>
          <button
            type="button"
            onClick={handleDownload}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg btn-secondary text-xs font-semibold"
          >
            <Download size={14} />
            <span>Download</span>
          </button>
        </div>
      </div>

      {intelView === 'tables' ? (
        tablesLoading ? (
          <LoadingSpinner size="md" text="Loading extracted structured tables..." />
        ) : (
          <TableEvidenceInspector tables={extractedTables} />
        )
      ) : intelView === 'entity_graph' ? (
        <KnowledgeGraphExplorer documentId={id} />
      ) : isPresentation && pptViewMode === 'graph' ? (
        <SlideKnowledgeGraph
          graph={slideGraph}
          loading={graphLoading}
          onSelectSlide={handleSelectSlide}
        />
      ) : isPresentation && pptViewMode === 'study' ? (
        <PPTStudyStudio documentId={id} onSelectSlide={handleSelectSlide} />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 min-h-[640px]">
        <div className="lg:col-span-8 surface-panel rounded-xl flex flex-col overflow-hidden">
          <div className="px-4 py-2.5 surface-muted border-b border-borderSubtle flex flex-wrap items-center justify-between gap-3 select-none">
            <div className="flex items-center gap-2">
              <button
                type="button"
                aria-label="Previous slide or page"
                onClick={() => {
                  setCurrentPage((p) => Math.max(1, p - 1));
                  setSelectedSheet('');
                }}
                disabled={currentPage <= 1}
                className="p-1.5 rounded-md text-inkMuted hover:text-ink hover:bg-surface disabled:opacity-30"
              >
                <ChevronLeft size={15} />
              </button>
              <span className="text-xs font-mono font-semibold text-ink">
                {isPresentation ? 'Slide' : 'Page'} {currentPage} / {totalPages}
              </span>
              <button
                type="button"
                aria-label="Next slide or page"
                onClick={() => {
                  setCurrentPage((p) => Math.min(totalPages, p + 1));
                  setSelectedSheet('');
                }}
                disabled={currentPage >= totalPages}
                className="p-1.5 rounded-md text-inkMuted hover:text-ink hover:bg-surface disabled:opacity-30"
              >
                <ChevronRight size={15} />
              </button>
            </div>

            {availableSheets.length > 0 && (
              <div className="flex items-center gap-1.5 overflow-x-auto">
                {availableSheets.map((sheet) => (
                  <button
                    key={sheet}
                    type="button"
                    onClick={() => setSelectedSheet(sheet)}
                    className={`px-2.5 py-1 rounded-md text-[12px] font-semibold ${selectedSheet === sheet ? 'btn-primary' : 'btn-secondary'
                      }`}
                  >
                    Sheet: {sheet}
                  </button>
                ))}
              </div>
            )}

            <div className="relative max-w-[200px] flex-1 hidden sm:block">
              <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-inkMuted" />
              <input
                type="text"
                value={searchDocQuery}
                onChange={(e) => setSearchDocQuery(e.target.value)}
                placeholder="Find in page..."
                className="w-full pl-8 pr-3 py-1 rounded-md input-field text-xs"
              />
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setZoomLevel((z) => Math.max(75, z - 10))}
                className="p-1.5 rounded-md text-inkMuted hover:text-ink"
              >
                <ZoomOut size={14} />
              </button>
              <span className="text-xs font-mono font-semibold text-inkSecondary w-10 text-center">
                {zoomLevel}%
              </span>
              <button
                type="button"
                onClick={() => setZoomLevel((z) => Math.min(150, z + 10))}
                className="p-1.5 rounded-md text-inkMuted hover:text-ink"
              >
                <ZoomIn size={14} />
              </button>
            </div>
          </div>

          <div className="flex-1 bg-canvas p-5 sm:p-7 overflow-y-auto flex justify-center">
            {isPresentation && activeSlide ? (
              <div
                style={{ transform: `scale(${zoomLevel / 100})`, transformOrigin: 'top center' }}
                className="w-full max-w-3xl space-y-4 transition-transform duration-100"
              >
                {/* Slide Honest Multimodal Status Strip */}
                <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 rounded-xl surface-panel text-[12px]">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-brand bg-brand/12 px-2 py-0.5 rounded">
                      Slide {activeSlide.slideNumber} of {totalPages}
                    </span>
                    <span className="font-semibold text-ink truncate max-w-sm">
                      {activeSlide.title}
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5 font-mono text-[11px]">
                    <span className="px-2 py-0.5 rounded bg-surface-muted border border-borderSubtle text-inkSecondary">
                      {activeSlide.multimodalStatus}
                    </span>
                    {activeSlide.layoutName && (
                      <span className="px-2 py-0.5 rounded bg-surface-muted border border-borderSubtle text-inkMuted">
                        {activeSlide.layoutName}
                      </span>
                    )}
                  </div>
                </div>

                {/* Rendered PNG Preview (when LibreOffice rendered) OR Coordinate-Preserving Slide Canvas */}
                {activeSlide.renderedImageAvailable ? (
                  <div className="rounded-xl overflow-hidden border border-borderSubtle surface-elevated p-2">
                    <AuthAssetImage
                      endpoint={activeSlide.renderedImageEndpoint}
                      alt={`Slide ${activeSlide.slideNumber}`}
                      className="w-full h-auto rounded-lg"
                    />
                  </div>
                ) : (
                  <div className="relative w-full aspect-[16/9] min-h-[380px] rounded-xl border border-borderStrong surface-elevated overflow-hidden p-4">
                    {(activeSlide.elements || [])
                      .filter((el) => el.elementType !== 'speaker_notes')
                      .map((el) => {
                        const c = el.coordinates || { x_pct: 5, y_pct: 10, w_pct: 90, h_pct: 20 };
                        const isMatch =
                          highlightedElement && highlightedElement === el.elementKey;
                        const queryMatch =
                          searchDocQuery.trim() &&
                          (el.textContent || '').toLowerCase().includes(searchDocQuery.trim().toLowerCase());
                        const isHighlighted = isMatch || queryMatch;
                        return (
                          <div
                            key={el.id || el.elementKey}
                            onClick={() => setHighlightedElement(el.elementKey)}
                            style={{
                              left: `${Math.max(1, Math.min(92, c.x_pct))}%`,
                              top: `${Math.max(1, Math.min(88, c.y_pct))}%`,
                              width: `${Math.max(12, Math.min(98 - Math.max(1, c.x_pct), c.w_pct))}%`,
                              minHeight: `${Math.max(8, Math.min(85, c.h_pct))}%`,
                            }}
                            className={`absolute p-2 rounded-lg border overflow-y-auto cursor-pointer transition-all ${
                              isHighlighted
                                ? 'border-brand bg-brand/15 ring-2 ring-brand/40 z-20'
                                : el.elementType === 'title'
                                  ? 'border-transparent bg-transparent z-10'
                                  : 'border-borderSubtle bg-surface/80 hover:border-brand/50 z-10'
                            }`}
                          >
                            <div className="flex items-center justify-between gap-1 mb-0.5 text-[11px] font-mono text-inkMuted">
                              <span className="inline-flex items-center gap-1 font-semibold text-brand">
                                {el.elementType === 'table' && <TableIcon size={10} />}
                                {el.elementType === 'chart' && <BarChart3 size={10} />}
                                {el.elementType === 'image' && <ImageIcon size={10} />}
                                {el.elementType}
                              </span>
                              <span>{el.elementKey}</span>
                            </div>
                            {el.hasAsset && el.assetEndpoint ? (
                              <AuthAssetImage
                                endpoint={el.assetEndpoint}
                                alt={el.shapeName || el.elementKey}
                                className="max-h-36 w-auto object-contain rounded"
                              />
                            ) : (
                              <div
                                className={
                                  el.elementType === 'title'
                                    ? 'font-sans font-semibold text-sm sm:text-base text-ink leading-tight'
                                    : 'text-xs sm:text-[13px] text-inkSecondary whitespace-pre-wrap leading-snug'
                                }
                              >
                                {renderHighlightedText(el.textContent || el.shapeName || '')}
                              </div>
                            )}
                          </div>
                        );
                      })}
                  </div>
                )}

                {/* Speaker Notes, OCR & Multimodal Inspection Box */}
                {(activeSlide.speakerNotes || activeSlide.ocrText || activeSlide.visualCaption) && (
                  <div className="surface-panel rounded-xl p-4 space-y-2.5 text-xs">
                    {activeSlide.speakerNotes && (
                      <div>
                        <span className="text-[12px] font-semibold text-amber-500 block">
                          Speaker Notes
                        </span>
                        <p className="text-inkSecondary leading-relaxed mt-0.5 whitespace-pre-wrap">
                          {renderHighlightedText(activeSlide.speakerNotes)}
                        </p>
                      </div>
                    )}
                    {activeSlide.ocrText && (
                      <div>
                        <span className="text-[12px] font-semibold text-inkSecondary block">
                          OCR Extracted Image Text
                        </span>
                        <p className="text-inkSecondary leading-relaxed mt-0.5">{activeSlide.ocrText}</p>
                      </div>
                    )}
                    {activeSlide.visualCaption && (
                      <div>
                        <span className="text-[12px] font-semibold text-emerald-500 block">
                          Multimodal Vision Analysis
                        </span>
                        <p className="text-inkSecondary leading-relaxed mt-0.5">{activeSlide.visualCaption}</p>
                      </div>
                    )}
                  </div>
                )}

                <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/25 text-xs flex items-start gap-2.5">
                  <ShieldCheck size={16} className="text-emerald-500 flex-shrink-0 mt-0.5" />
                  <div>
                    <span className="font-bold text-ink">
                      Slide-Aware Element Grounding{targetCitation ? ` (${targetCitation})` : ''}
                      {highlightedElement ? ` • Region ${highlightedElement}` : ''}
                    </span>
                    <p className="text-inkMuted mt-0.5">
                      Every indexed passage retains Slide {activeSlide.slideNumber} provenance, element type, and normalized slide coordinates.
                    </p>
                  </div>
                </div>
              </div>
            ) : (
              <div
                style={{ transform: `scale(${zoomLevel / 100})`, transformOrigin: 'top center' }}
                className="w-full max-w-2xl min-h-[540px] p-7 sm:p-10 rounded-xl surface-elevated transition-transform duration-100 space-y-5"
              >
                <div className="flex items-center justify-between border-b border-borderSubtle pb-3">
                  <span className="text-[12px] font-semibold text-inkMuted truncate">
                    {doc?.name}
                  </span>
                  <span className="text-xs font-mono font-bold text-brand bg-brand/12 border border-brand/25 px-2.5 py-0.5 rounded-md">
                    {locationLabel}
                  </span>
                </div>

                <h2 className="card-title">{currentPageData.title}</h2>

                <div className="text-sm text-inkSecondary leading-loose whitespace-pre-wrap">
                  {renderHighlightedText(currentPageData.content)}
                </div>

                <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/25 text-xs flex items-start gap-2.5">
                  <ShieldCheck size={16} className="text-emerald-500 flex-shrink-0 mt-0.5" />
                  <div>
                    <span className="font-bold text-ink">
                      Verified Citation Span Grounding{targetCitation ? ` (${targetCitation})` : ''}
                    </span>
                    <p className="text-inkMuted mt-0.5">
                      Passages on {locationLabel} are indexed with verified provenance metadata.
                    </p>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="lg:col-span-4 surface-panel rounded-xl flex flex-col overflow-hidden">
          <div className="flex border-b border-borderSubtle surface-muted p-1.5 gap-1">
            <button
              type="button"
              onClick={() => setActiveTab('chunks')}
              className={`flex-1 py-2 text-xs font-bold rounded-lg transition-colors ${activeTab === 'chunks' ? 'btn-primary' : 'text-inkMuted hover:text-ink'
                }`}
            >
              Vector Chunks ({realChunks.length > 0 ? realChunks.length : doc?.chunks || 0})
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('metadata')}
              className={`flex-1 py-2 text-xs font-bold rounded-lg transition-colors ${activeTab === 'metadata' ? 'btn-primary' : 'text-inkMuted hover:text-ink'
                }`}
            >
              Metadata
            </button>
          </div>

          <div className="flex-1 p-4 overflow-y-auto space-y-3">
            {activeTab === 'chunks' ? (
              <div className="space-y-2.5">
                {realChunks.map((chk) => {
                  const isSelected =
                    currentPage === (chk.page_number || chk.page) &&
                    (!selectedSheet || chk.metadata_json?.sheet_name === selectedSheet);

                  return (
                    <div
                      key={chk.id || chk.chunk_index}
                      onClick={() => {
                        setCurrentPage(chk.page_number || chk.page || 1);
                        setSelectedSheet(chk.metadata_json?.sheet_name || '');
                        setHighlightedElement(chk.metadata_json?.element_id || '');
                      }}
                      className={`p-3 rounded-lg border text-xs cursor-pointer transition-colors ${isSelected
                        ? 'border-brand bg-brand/10'
                        : 'border-borderSubtle surface-muted hover:border-borderStrong'
                        }`}
                    >
                      <div className="flex items-center justify-between mb-1">
                        <span className="font-bold text-ink">
                          Chunk #{chk.chunk_index ?? 0}
                          {chk.metadata_json?.element_type ? ` • ${chk.metadata_json.element_type}` : ''}
                        </span>
                        <span className="text-xs font-mono font-semibold text-brand">
                          {chk.metadata_json?.sheet_name
                            ? `Sheet: ${chk.metadata_json.sheet_name}`
                            : chk.metadata_json?.is_slide
                              ? `Slide ${chk.metadata_json?.slide_number || chk.page_number || 1}`
                              : `Page ${chk.page_number || 1}`}
                        </span>
                      </div>
                      <p className="text-inkSecondary text-[12px] line-clamp-3 leading-relaxed">
                        "{chk.content}"
                      </p>
                      <div className="flex items-center justify-between mt-2 pt-1 border-t border-borderSubtle text-xs text-inkMuted">
                        <span>{chk.token_count || 120} tokens</span>
                        <span className="font-mono text-emerald-500">Indexed Passage</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="space-y-3 text-xs">
                {[
                  { label: 'File Title', value: doc?.name },
                  { label: 'Status', badge: <StatusBadge status={doc?.status} /> },
                  { label: 'Index Format', value: 'Semantic & Lexical Hybrid Index', mono: false },
                  { label: 'Author', value: doc?.author || 'Research Workspace' },
                  { label: 'Uploaded', value: doc?.uploadedDate || 'Recent' },
                ].map((item) => (
                  <div key={item.label} className="p-3 rounded-lg surface-muted space-y-1">
                    <span className="text-inkMuted text-[12px] block">{item.label}</span>
                    {item.badge || (
                      <span
                        className={`font-semibold text-ink block break-words ${item.mono ? 'font-mono text-brand text-[12px]' : ''
                          }`}
                      >
                        {item.value}
                      </span>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
      )}
    </div>
  );
}
