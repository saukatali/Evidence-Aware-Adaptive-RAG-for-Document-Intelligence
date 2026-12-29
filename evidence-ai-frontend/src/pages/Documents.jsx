import { useState, useEffect, useRef } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { motion, AnimatePresence } from 'motion/react';
import {
  UploadCloud,
  Search,
  Grid,
  List,
  Eye,
  Trash2,
  ArrowUpDown,
  MessageSquare,
  Sparkles,
  Tag,
  Network,
  AlertTriangle,
  HelpCircle,
  Download,
  RotateCw,
} from 'lucide-react';
import {
  documentService,
  MAX_UPLOAD_SIZE_MB,
  MAX_UPLOAD_SIZE_BYTES,
  formatFileSize,
} from '../services/documentService';
import { exportService } from '../services/exportService';
import StatusBadge from '../components/common/StatusBadge';
import UploadModal from '../components/documents/UploadModal';
import EmptyState from '../components/common/EmptyState';
import { DocumentCardSkeleton } from '../components/motion/SkeletonCard';
import toast from 'react-hot-toast';

export default function Documents() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const initialSearch = searchParams.get('search') || '';

  const [documents, setDocuments] = useState([]);
  const [corpusInsights, setCorpusInsights] = useState(null);
  const [selectedDocId, setSelectedDocId] = useState(null);
  const [docInsights, setDocInsights] = useState(null);
  const [loadingInsights, setLoadingInsights] = useState(false);

  const [loading, setLoading] = useState(true);
  const [isUploadOpen, setIsUploadOpen] = useState(false);
  const [viewMode, setViewMode] = useState('list');
  const [dropActive, setDropActive] = useState(false);
  const [quickUploading, setQuickUploading] = useState(false);
  const [quickProgress, setQuickProgress] = useState(0);
  const quickInputRef = useRef(null);

  const [deleteTarget, setDeleteTarget] = useState(null);
  const [isDeleting, setIsDeleting] = useState(false);

  const [search, setSearch] = useState(initialSearch);
  const [typeFilter, setTypeFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [sortBy, setSortBy] = useState('newest');

  const loadDocumentsAndCorpus = async () => {
    setLoading(true);
    try {
      const [res, corpusRes] = await Promise.allSettled([
        documentService.getDocuments({ search, type: typeFilter, status: statusFilter }),
        documentService.getCorpusInsights(),
      ]);

      const rawData =
        res.status === 'fulfilled' && Array.isArray(res.value?.data) ? [...res.value.data] : [];

      if (sortBy === 'newest') {
        rawData.sort((a, b) => new Date(b.uploadedDate || 0) - new Date(a.uploadedDate || 0));
      } else if (sortBy === 'oldest') {
        rawData.sort((a, b) => new Date(a.uploadedDate || 0) - new Date(b.uploadedDate || 0));
      } else if (sortBy === 'name') {
        rawData.sort((a, b) => (a.name || '').localeCompare(b.name || ''));
      } else if (sortBy === 'size') {
        rawData.sort((a, b) => (b.sizeBytes || 0) - (a.sizeBytes || 0));
      }

      setDocuments(rawData);
      if (corpusRes.status === 'fulfilled') {
        setCorpusInsights(corpusRes.value?.data || null);
      }
      if (rawData.length > 0 && (!selectedDocId || !rawData.some((d) => d.id === selectedDocId))) {
        setSelectedDocId(rawData[0].id);
      } else if (rawData.length === 0) {
        setSelectedDocId(null);
      }
    } catch {
      toast.error('Failed to load documents');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDocumentsAndCorpus();
  }, [search, typeFilter, statusFilter, sortBy]);

  useEffect(() => {
    if (!selectedDocId) {
      setDocInsights(null);
      return undefined;
    }
    let active = true;
    async function loadInsights() {
      setLoadingInsights(true);
      try {
        const res = await documentService.getDocumentInsights(selectedDocId);
        if (active) setDocInsights(res?.data || null);
      } catch {
        if (active) setDocInsights(null);
      } finally {
        if (active) setLoadingInsights(false);
      }
    }
    loadInsights();
    return () => {
      active = false;
    };
  }, [selectedDocId]);

  const handleOpenDocChat = (doc, promptText = '') => {
    if (!doc?.id) return;
    const statusLower = String(doc.status || '').toLowerCase();
    if (statusLower === 'failed') {
      toast.error(`"${doc.name}" failed to index. Please re-upload it before chatting.`);
      return;
    }
    if (statusLower === 'processing' || statusLower === 'uploaded') {
      toast('This document is still being processed. Opening chat with its context...');
    }
    const params = new URLSearchParams({
      docId: String(doc.id),
      newChat: '1',
    });
    if (promptText) {
      params.set('prompt', promptText);
    }
    navigate(`/assistant?${params.toString()}`, {
      state: {
        selectedDocument: {
          id: doc.id,
          name: doc.name,
          type: doc.type,
          pages: doc.pages,
          chunks: doc.chunks,
          status: doc.status,
        },
        newDocChatToken: Date.now(),
      },
    });
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setIsDeleting(true);
    try {
      await documentService.deleteDocument(deleteTarget.id);
      toast.success(`"${deleteTarget.name}" deleted`);
      setDeleteTarget(null);
      loadDocumentsAndCorpus();
    } catch {
      toast.error('Failed to delete document');
    } finally {
      setIsDeleting(false);
    }
  };

  const handleQuickUploadFiles = async (fileList) => {
    const files = Array.from(fileList || []);
    const validExtensions = ['pdf', 'docx', 'txt', 'doc', 'xlsx', 'xls', 'pptx', 'ppt'];
    const valid = files.filter((f) => {
      const ext = f.name.split('.').pop().toLowerCase();
      if (!validExtensions.includes(ext)) return false;
      if (f.size > MAX_UPLOAD_SIZE_BYTES) {
        toast.error(`"${f.name}" (${formatFileSize(f.size)}) exceeds the ${MAX_UPLOAD_SIZE_MB} MB limit.`);
        return false;
      }
      return f.size > 0;
    });
    if (valid.length === 0) {
      return;
    }
    setQuickUploading(true);
    setQuickProgress(10);
    try {
      let okCount = 0;
      for (const file of valid) {
        const res = await documentService.uploadDocument(
          file,
          (p) => setQuickProgress(Math.round(p * 0.4)),
          { asyncMode: true }
        );
        const doc = res?.data;
        if (doc?.id && (doc.status || '').toLowerCase() !== 'indexed') {
          for (let i = 0; i < 240; i++) {
            await new Promise((r) => setTimeout(r, 1000));
            const stRes = await documentService.getDocumentStatus(doc.id);
            const st = stRes?.data;
            if (!st) continue;
            setQuickProgress(Math.round(40 + (st.processingProgress || 0) * 0.6));
            if (st.processingStage === 'completed' || (st.status || '').toLowerCase() === 'indexed') {
              okCount += 1;
              break;
            }
            if (st.processingStage === 'failed' || (st.status || '').toLowerCase() === 'failed') {
              throw new Error(st.errorMessage || `Failed to process "${file.name}"`);
            }
          }
        } else {
          okCount += 1;
        }
      }
      toast.success(`Uploaded and indexed ${okCount} document(s)`);
      loadDocumentsAndCorpus();
    } catch (err) {
      toast.error(err.response?.data?.message || err.response?.data?.detail || err.message || 'Upload failed');
      loadDocumentsAndCorpus();
    } finally {
      setQuickUploading(false);
      setQuickProgress(0);
    }
  };

  const classificationMap = {};
  (corpusInsights?.classifications || []).forEach((item) => {
    classificationMap[item.documentId] = item.classification;
  });

  const getFormatBadge = (type) => {
    const t = (type || '').toLowerCase();
    return (
      <span
        className="w-10 h-8 rounded-lg flex items-center justify-center font-mono font-semibold text-xs flex-shrink-0 surface-muted text-inkSecondary"
      >
        {t.toUpperCase() || 'TXT'}
      </span>
    );
  };

  return (
    <div className="space-y-6 pb-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="page-title font-content">
            Documents
          </h1>
          <p className="page-intro">
            Every file is classified, searched for key terms, and checked for duplicates when you add it.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => exportService.downloadReport({ reportType: 'corpus_inventory', format: 'csv' }).then((f) => toast.success(`Downloaded ${f}`)).catch(() => toast.error('Export failed'))}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg btn-secondary text-xs font-semibold"
          >
            <Download size={14} />
            <span>Export CSV</span>
          </button>
          <button
            type="button"
            onClick={() => setIsUploadOpen(true)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg btn-primary text-xs font-semibold"
          >
            <UploadCloud size={15} />
            <span>Add documents</span>
          </button>
        </div>
      </div>

      {/* Duplicate Alert Strip */}
      {corpusInsights?.duplicates?.length > 0 && (
        <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/25 flex items-start gap-2.5 text-xs">
          <AlertTriangle size={16} className="text-amber-500 flex-shrink-0 mt-0.5" />
          <div className="space-y-0.5">
            <span className="font-semibold text-ink">Duplicate Content Alert:</span>{' '}
            {corpusInsights.duplicates.map((dup, i) => (
              <span key={i} className="text-inkSecondary">
                {dup.docA.name} & {dup.docB.name} ({Math.round(dup.similarity * 100)}% match — {dup.reason})
                {i < corpusInsights.duplicates.length - 1 ? '; ' : ''}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Drag & Drop Quick Upload Bar */}
      <div
        onDragEnter={(e) => {
          e.preventDefault();
          setDropActive(true);
        }}
        onDragOver={(e) => {
          e.preventDefault();
          setDropActive(true);
        }}
        onDragLeave={() => setDropActive(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDropActive(false);
          handleQuickUploadFiles(e.dataTransfer.files);
        }}
        onClick={() => !quickUploading && quickInputRef.current?.click()}
        className={`relative overflow-hidden rounded-xl p-4 border-2 border-dashed cursor-pointer transition-colors flex flex-col sm:flex-row items-center justify-between gap-3 ${
          dropActive
            ? 'border-brand bg-brand/10'
            : 'border-borderStrong surface-panel hover:border-brand/60'
        }`}
      >
        {quickUploading && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-0 top-0 h-10 bg-gradient-to-b from-transparent via-brand/20 to-transparent animate-scan-sweep"
          />
        )}
        <input
          ref={quickInputRef}
          type="file"
          multiple
          accept=".pdf,.docx,.doc,.txt,.xlsx,.xls,.pptx,.ppt"
          onChange={(e) => handleQuickUploadFiles(e.target.files)}
          className="hidden"
        />
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-lg bg-brand/12 text-brand flex items-center justify-center flex-shrink-0">
            <UploadCloud size={18} />
          </div>
          <div>
            <p className="text-xs sm:text-sm font-semibold text-ink">
              {quickUploading
                ? `Auto-extracting, chunking & classifying (${quickProgress}%)...`
                : 'Drop PDF, DOCX, PPTX, XLSX, or TXT files here for instant automated ingestion'}
            </p>
            <p className="text-[12px] text-inkMuted">
              Slide-aware PPTX indexing extracts coordinates, charts, tables, speaker notes & Slide Knowledge Graph
            </p>
          </div>
        </div>
        <span className="px-3 py-1.5 rounded-lg btn-secondary text-xs font-semibold whitespace-nowrap">
          {quickUploading ? 'Indexing...' : 'Browse Files'}
        </span>
      </div>

      {/* Master-Detail Split Layout */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        {/* LEFT MASTER LIST (7 cols) */}
        <div className="xl:col-span-7 space-y-4">
          {/* Search & Filters */}
          <div className="surface-panel rounded-xl p-3.5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="relative flex-1 min-w-[200px]">
                <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-inkMuted" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Filter corpus by filename or summary..."
                  className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg input-field"
                />
              </div>

              <div className="flex items-center gap-2">
                <div className="flex items-center p-0.5 surface-muted rounded-lg">
                  <button
                    type="button"
                    onClick={() => setViewMode('list')}
                    className={`p-1.5 rounded-md text-xs ${
                      viewMode === 'list' ? 'bg-surface text-brand shadow-xs' : 'text-inkMuted'
                    }`}
                    title="Table view"
                  >
                    <List size={14} />
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode('grid')}
                    className={`p-1.5 rounded-md text-xs ${
                      viewMode === 'grid' ? 'bg-surface text-brand shadow-xs' : 'text-inkMuted'
                    }`}
                    title="Grid view"
                  >
                    <Grid size={14} />
                  </button>
                </div>

                <div className="flex items-center gap-1">
                  <ArrowUpDown size={13} className="text-inkMuted" />
                  <select
                    value={sortBy}
                    onChange={(e) => setSortBy(e.target.value)}
                    className="input-field rounded-lg px-2 py-1 text-xs font-medium"
                  >
                    <option value="newest">Newest</option>
                    <option value="oldest">Oldest</option>
                    <option value="name">Name (A-Z)</option>
                    <option value="size">File Size</option>
                  </select>
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-borderSubtle text-[12px]">
              {['all', 'pdf', 'docx', 'pptx', 'xlsx', 'txt'].map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => setTypeFilter(t)}
                  className={`px-2.5 py-1 rounded-md font-semibold uppercase transition-colors ${
                    typeFilter === t ? 'btn-primary' : 'surface-muted text-inkMuted hover:text-ink'
                  }`}
                >
                  {t}
                </button>
              ))}
              <span className="text-borderStrong mx-1">|</span>
              {['all', 'indexed', 'processing', 'failed'].map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setStatusFilter(s)}
                  className={`px-2.5 py-1 rounded-md font-semibold capitalize transition-colors ${
                    statusFilter === s
                      ? 'btn-primary'
                      : 'surface-muted text-inkMuted hover:text-ink'
                  }`}
                >
                  {s}
                </button>
              ))}
            </div>
          </div>

          {/* Document Table or Cards */}
          {loading ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {[1, 2, 3, 4].map((n) => (
                <DocumentCardSkeleton key={n} />
              ))}
            </div>
          ) : documents.length === 0 ? (
            <EmptyState
              title="No documents match criteria"
              description="Reset filters or upload a file to run automated indexing and topic tagging."
              actionButton={
                <button
                  type="button"
                  onClick={() => setIsUploadOpen(true)}
                  className="px-4 py-2 btn-primary text-xs font-semibold rounded-lg"
                >
                  Add documents
                </button>
              }
            />
          ) : viewMode === 'list' ? (
            <div className="surface-panel rounded-xl overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[13px] border-collapse">
                  <thead>
                    <tr className="border-b border-borderSubtle surface-muted text-inkMuted font-semibold">
                      <th className="py-3 px-4">Document & Classification</th>
                      <th className="py-3 px-3">Status</th>
                      <th className="py-3 px-3">Chunks</th>
                      <th className="py-3 px-4 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-borderSubtle">
                    {documents.map((doc) => {
                      const isSelected = doc.id === selectedDocId;
                      return (
                        <tr
                          key={doc.id}
                          onClick={() => setSelectedDocId(doc.id)}
                          className={`cursor-pointer transition-colors ${
                            isSelected ? 'bg-brand/8' : 'hover:bg-mutedSurface/55'
                          }`}
                        >
                          <td className="py-3 px-4">
                            <div className="flex items-center gap-3">
                              {getFormatBadge(doc.type)}
                              <div className="min-w-0">
                                <p className="font-semibold text-ink truncate max-w-[210px]">
                                  {doc.name}
                                </p>
                                <span className="text-[12px] text-inkMuted">
                                  {classificationMap[doc.id] || doc.size}
                                </span>
                              </div>
                            </div>
                          </td>
                          <td className="py-3 px-3">
                            <div className="flex flex-col items-start gap-1">
                              <StatusBadge status={doc.status} />
                              {doc.ocrUsed && (
                                <span className="text-[10.5px] font-mono text-brand font-semibold">
                                  OCR · {doc.ocrPagesCount || 0}p
                                </span>
                              )}
                            </div>
                          </td>
                          <td className="py-3 px-3 font-mono text-[12px] text-inkSecondary">
                            {doc.pages || 1}p / {doc.chunks || 0}c
                          </td>
                          <td className="py-3 px-4 text-right">
                            <div
                              className="flex items-center justify-end gap-1"
                              onClick={(e) => e.stopPropagation()}
                            >
                              <button
                                type="button"
                                onClick={() => navigate(`/documents/${doc.id}`)}
                                className="p-1.5 rounded-md text-inkMuted hover:text-brand hover:bg-mutedSurface"
                                title="Open in Document Viewer"
                              >
                                <Eye size={14} />
                              </button>
                              {String(doc.status || '').toLowerCase() === 'failed' && (
                                <button
                                  type="button"
                                  title="Retry OCR & Indexing"
                                  onClick={async (e) => {
                                    e.stopPropagation();
                                    try {
                                      await documentService.retryDocument(doc.id, true);
                                      toast.success(`Retrying "${doc.name}" in background...`);
                                      loadDocumentsAndCorpus();
                                    } catch (err) {
                                      toast.error(err.response?.data?.message || 'Retry failed');
                                    }
                                  }}
                                  className="p-1.5 rounded-md text-brand hover:bg-brand/12"
                                >
                                  <RotateCw size={14} />
                                </button>
                              )}
                              <button
                                type="button"
                                data-testid={`doc-chat-btn-${doc.id}`}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleOpenDocChat(doc);
                                }}
                                className="p-1.5 rounded-md text-inkMuted hover:text-brand hover:bg-mutedSurface transition-colors"
                                title="Ask AI about this document"
                                aria-label={`Chat with ${doc.name}`}
                              >
                                <MessageSquare size={14} />
                              </button>
                              <button
                                type="button"
                                onClick={() => setDeleteTarget(doc)}
                                className="p-1.5 rounded-md text-inkMuted hover:text-rose-500 hover:bg-rose-500/10"
                                title="Delete"
                              >
                                <Trash2 size={14} />
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              {documents.map((doc) => {
                const isSelected = doc.id === selectedDocId;
                return (
                  <div
                    key={doc.id}
                    onClick={() => setSelectedDocId(doc.id)}
                    className={`surface-panel surface-interactive rounded-xl p-4 cursor-pointer space-y-3 ${
                      isSelected ? 'border-brand ring-1 ring-brand/30' : ''
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      {getFormatBadge(doc.type)}
                      <StatusBadge status={doc.status} />
                    </div>
                    <div>
                      <h3 className="text-[15px] font-semibold text-ink truncate">{doc.name}</h3>
                      <p className="text-[12px] text-brand font-medium mt-0.5">
                        {classificationMap[doc.id] || 'Indexed Document'}
                      </p>
                    </div>
                    <div className="pt-2 border-t border-borderSubtle flex items-center justify-between text-[12px] text-inkMuted">
                      <span className="font-mono">
                        {doc.size} • {doc.chunks || 0} chunks
                      </span>
                      <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          onClick={() => navigate(`/documents/${doc.id}`)}
                          className="p-1 text-inkMuted hover:text-brand"
                          title="Open Viewer"
                        >
                          <Eye size={14} />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleOpenDocChat(doc)}
                          className="p-1 text-inkMuted hover:text-brand"
                          title="Ask AI about this document"
                          aria-label={`Chat with ${doc.name}`}
                        >
                          <MessageSquare size={14} />
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeleteTarget(doc)}
                          className="p-1 text-inkMuted hover:text-rose-500"
                          title="Delete"
                        >
                          <Trash2 size={14} />
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* RIGHT AI DOCUMENT INTELLIGENCE INSPECTOR (5 cols) */}
        <div className="xl:col-span-5 surface-panel rounded-2xl p-5 space-y-5 sticky top-20">
          {!selectedDocId ? (
            <div className="py-12 text-center space-y-2">
              <Sparkles size={24} className="mx-auto text-inkMuted" />
              <p className="text-xs font-semibold text-ink">Select a document to inspect AI insights</p>
              <p className="text-[12px] text-inkMuted">
                View auto-classification, entities, topics, related documents, and suggested queries.
              </p>
            </div>
          ) : loadingInsights ? (
            <div className="py-10 text-center space-y-2">
              <div className="w-6 h-6 mx-auto border-2 border-brand border-t-transparent rounded-full animate-spin" />
              <p className="text-xs text-inkMuted">Extracting document intelligence...</p>
            </div>
          ) : docInsights ? (
            <>
              <div className="flex items-start justify-between gap-3 border-b border-borderSubtle pb-4">
                <div className="min-w-0">
                  <span className="inline-flex items-center gap-1 text-[12px] font-semibold text-brand">
                    <Sparkles size={11} /> Automated Intelligence
                  </span>
                  <h2 className="card-title truncate mt-1">
                    {docInsights.documentName}
                  </h2>
                  <p className="text-xs text-inkMuted mt-0.5">{docInsights.classification}</p>
                </div>

                <button
                  type="button"
                  onClick={() => navigate(`/documents/${docInsights.documentId}`)}
                  className="px-3 py-1.5 rounded-lg btn-primary text-xs font-semibold flex items-center gap-1 flex-shrink-0"
                >
                  <Eye size={13} />
                  <span>Open Reader</span>
                </button>
              </div>

              {docInsights.failureExplanation && (
                <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/25 text-xs text-rose-500">
                  <strong>Failure Diagnosis:</strong> {docInsights.failureExplanation}
                </div>
              )}

              {/* Summary */}
              <div className="space-y-1.5">
                <span className="text-[12px] font-semibold text-inkMuted">
                  Extracted Overview
                </span>
                <p className="text-xs text-inkSecondary leading-relaxed p-3 rounded-xl surface-muted">
                  {docInsights.summary}
                </p>
              </div>

              {/* Topics & Keywords */}
              {(docInsights.topics?.length > 0 || docInsights.keywords?.length > 0) && (
                <div className="space-y-2">
                  <span className="text-[12px] font-semibold text-inkMuted flex items-center gap-1">
                    <Tag size={11} /> Topics & Key Terms
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {(docInsights.topics || []).map((t) => (
                      <span
                        key={t}
                        className="px-2 py-0.5 rounded-md text-[12px] font-semibold bg-brand/12 text-brand border border-brand/25"
                      >
                        {t}
                      </span>
                    ))}
                    {(docInsights.keywords || []).slice(0, 6).map((kw) => (
                      <span
                        key={kw}
                        className="px-2 py-0.5 rounded-md text-[12px] font-mono surface-muted text-inkSecondary"
                      >
                        #{kw}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {/* Extracted Entities */}
              {docInsights.entities && (
                <div className="grid grid-cols-2 gap-2.5 text-xs">
                  <div className="p-2.5 rounded-lg surface-muted">
                    <span className="text-[12px] font-semibold text-inkMuted block mb-1">
                      Acronyms & Orgs
                    </span>
                    <p className="text-[12px] font-mono text-ink line-clamp-2">
                      {[...(docInsights.entities.acronyms || []), ...(docInsights.entities.organizations || [])]
                        .slice(0, 5)
                        .join(', ') || 'None detected'}
                    </p>
                  </div>
                  <div className="p-2.5 rounded-lg surface-muted">
                    <span className="text-[12px] font-semibold text-inkMuted block mb-1">
                      Metrics & Years
                    </span>
                    <p className="text-[12px] font-mono text-ink line-clamp-2">
                      {[...(docInsights.entities.metrics || []), ...(docInsights.entities.years || [])]
                        .slice(0, 5)
                        .join(', ') || 'None detected'}
                    </p>
                  </div>
                </div>
              )}

              {/* Related Corpus Documents */}
              {docInsights.relatedDocuments?.length > 0 && (
                <div className="space-y-2">
                  <span className="text-[12px] font-semibold text-inkMuted flex items-center gap-1">
                    <Network size={11} /> Discovered Relationships
                  </span>
                  <div className="space-y-1.5">
                    {docInsights.relatedDocuments.slice(0, 3).map((rel) => (
                      <div
                        key={rel.documentId}
                        onClick={() => setSelectedDocId(rel.documentId)}
                        className="p-2.5 rounded-lg surface-muted flex items-center justify-between gap-2 text-xs cursor-pointer hover:border-borderStrong"
                      >
                        <div className="min-w-0">
                          <p className="font-semibold text-ink truncate">{rel.documentName}</p>
                          {rel.sharedKeywords?.length > 0 && (
                            <p className="text-[12px] text-inkMuted truncate">
                              Shared: {rel.sharedKeywords.join(', ')}
                            </p>
                          )}
                        </div>
                        <span className="font-mono text-[12px] font-semibold text-inkSecondary">
                          {Math.round(rel.similarity * 100)}%
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Suggested Research Questions */}
              {docInsights.suggestedQuestions?.length > 0 && (
                <div className="space-y-2 pt-2 border-t border-borderSubtle">
                  <span className="text-[12px] font-semibold text-inkMuted flex items-center gap-1">
                    <HelpCircle size={11} /> Suggested Questions
                  </span>
                  <div className="space-y-1.5">
                    {docInsights.suggestedQuestions.map((q, i) => (
                      <button
                        key={i}
                        type="button"
                        onClick={() => {
                          const targetDoc = documents.find((d) => d.id === docInsights.documentId) || {
                            id: docInsights.documentId,
                            name: docInsights.documentName || docInsights.title,
                            status: 'Indexed',
                          };
                          handleOpenDocChat(targetDoc, q);
                        }}
                        className="w-full text-left p-2.5 rounded-lg surface-muted hover:border-brand/50 text-xs text-inkSecondary hover:text-ink transition-colors flex items-center justify-between gap-2"
                      >
                        <span className="line-clamp-2">{q}</span>
                        <MessageSquare size={13} className="text-brand flex-shrink-0" />
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : null}
        </div>
      </div>

      {/* Delete Confirmation Modal */}
      <AnimatePresence>
        {deleteTarget && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-xs"
          >
            <motion.div
              initial={{ opacity: 0, scale: 0.96 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.96 }}
              className="surface-elevated rounded-2xl max-w-sm w-full p-6 space-y-4"
            >
              <div className="w-10 h-10 rounded-xl bg-rose-500/15 text-rose-500 flex items-center justify-center">
                <Trash2 size={18} />
              </div>
              <div className="space-y-1">
                <h3 className="text-base font-bold text-ink">Delete Document?</h3>
                <p className="text-xs text-inkMuted leading-relaxed">
                  Permanently remove <span className="font-semibold text-ink">{deleteTarget.name}</span>{' '}
                  and all of its indexed passages and citations?
                </p>
              </div>
              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setDeleteTarget(null)}
                  disabled={isDeleting}
                  className="px-4 py-2 rounded-lg btn-secondary text-xs font-semibold"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleConfirmDelete}
                  disabled={isDeleting}
                  className="px-4 py-2 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold disabled:opacity-50"
                >
                  {isDeleting ? 'Deleting...' : 'Delete Permanently'}
                </button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      <UploadModal
        isOpen={isUploadOpen}
        onClose={() => setIsUploadOpen(false)}
        onUploadComplete={loadDocumentsAndCorpus}
      />
    </div>
  );
}
