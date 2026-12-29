import { useState, useRef, useEffect } from 'react';
import { motion, AnimatePresence } from 'motion/react';
import {
  UploadCloud,
  File,
  X,
  CheckCircle2,
  AlertCircle,
  RotateCw,
  ScanText,
  Loader2,
} from 'lucide-react';
import {
  documentService,
  MAX_UPLOAD_SIZE_MB,
  MAX_UPLOAD_SIZE_BYTES,
  SUPPORTED_UPLOAD_EXTENSIONS,
  formatFileSize,
} from '../../services/documentService';
import toast from 'react-hot-toast';

const STAGE_LABELS = {
  queued: 'Queued',
  uploaded: 'Uploaded',
  extracting: 'Extracting text',
  ocr_processing: 'Running OCR',
  chunking: 'Chunking',
  embedding: 'Embedding (768-d)',
  indexing: 'Indexing',
  completed: 'Indexed',
  failed: 'Failed',
};

function makeItemId(file) {
  return `${file.name}-${file.size}-${file.lastModified}-${Math.random().toString(36).slice(2, 7)}`;
}

export default function UploadModal({ isOpen, onClose, onUploadComplete }) {
  const [dragActive, setDragActive] = useState(false);
  const [items, setItems] = useState([]);
  const [maxSizeMb, setMaxSizeMb] = useState(MAX_UPLOAD_SIZE_MB);
  const [ocrInfo, setOcrInfo] = useState(null);
  const [isRunning, setIsRunning] = useState(false);

  const fileInputRef = useRef(null);
  const abortMapRef = useRef(new Map());
  const pollStopRef = useRef(false);

  useEffect(() => {
    if (!isOpen) return undefined;
    pollStopRef.current = false;
    let active = true;
    documentService
      .getUploadConfig()
      .then((res) => {
        if (!active || !res?.data) return;
        if (res.data.maxUploadSizeMb) setMaxSizeMb(res.data.maxUploadSizeMb);
        if (res.data.ocr) setOcrInfo(res.data.ocr);
      })
      .catch(() => {});
    return () => {
      active = false;
      pollStopRef.current = true;
    };
  }, [isOpen]);

  const updateItem = (id, patch) => {
    setItems((prev) => prev.map((it) => (it.id === id ? { ...it, ...patch } : it)));
  };

  const handleDrag = (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === 'dragenter' || e.type === 'dragover') {
      setDragActive(true);
    } else if (e.type === 'dragleave') {
      setDragActive(false);
    }
  };

  const handleFiles = (rawFiles) => {
    const maxBytes = maxSizeMb * 1024 * 1024 || MAX_UPLOAD_SIZE_BYTES;
    const nextItems = [];

    for (const file of rawFiles) {
      const ext = file.name.includes('.') ? file.name.split('.').pop().toLowerCase() : '';
      if (!SUPPORTED_UPLOAD_EXTENSIONS.includes(ext)) {
        toast.error(`"${file.name}": unsupported format. Allowed: PDF, DOCX, DOC, PPTX, PPT, XLSX, XLS, TXT.`);
        continue;
      }
      if (file.size === 0) {
        toast.error(`"${file.name}" is empty (0 bytes).`);
        continue;
      }
      if (file.size > maxBytes) {
        toast.error(
          `"${file.name}" is ${formatFileSize(file.size)}, exceeding the ${maxSizeMb} MB limit per file.`
        );
        nextItems.push({
          id: makeItemId(file),
          file,
          documentId: null,
          status: 'failed',
          stage: 'failed',
          uploadProgress: 0,
          processingProgress: 0,
          indexingLabel: 'Rejected',
          error: `Exceeds maximum upload size of ${maxSizeMb} MB (${formatFileSize(file.size)}).`,
          ocrUsed: false,
          ocrPagesCount: 0,
          currentPage: null,
          totalPages: null,
          ocrConfidence: null,
          tooLarge: true,
        });
        continue;
      }

      nextItems.push({
        id: makeItemId(file),
        file,
        documentId: null,
        status: 'queued',
        stage: 'queued',
        uploadProgress: 0,
        processingProgress: 0,
        indexingLabel: 'Waiting',
        error: null,
        ocrUsed: false,
        ocrPagesCount: 0,
        currentPage: null,
        totalPages: null,
        ocrConfidence: null,
        tooLarge: false,
      });
    }

    if (nextItems.length > 0) {
      setItems((prev) => [...prev, ...nextItems]);
    }
  };

  const handleDrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    if (e.dataTransfer.files?.length > 0) {
      handleFiles(Array.from(e.dataTransfer.files));
    }
  };

  const handleFileInput = (e) => {
    if (e.target.files?.length > 0) {
      handleFiles(Array.from(e.target.files));
      e.target.value = '';
    }
  };

  const removeOrCancelItem = (itemId) => {
    const ctrl = abortMapRef.current.get(itemId);
    if (ctrl) {
      ctrl.abort();
      abortMapRef.current.delete(itemId);
    }
    setItems((prev) => prev.filter((it) => it.id !== itemId));
  };

  const pollUntilDone = async (itemId, documentId) => {
    const maxAttempts = 360; // up to ~7.5 min for very large scanned PDFs
    for (let attempt = 0; attempt < maxAttempts; attempt++) {
      if (pollStopRef.current) return { completed: false, cancelled: true };
      await new Promise((r) => setTimeout(r, attempt < 10 ? 900 : 1400));
      if (pollStopRef.current) return { completed: false, cancelled: true };

      try {
        const res = await documentService.getDocumentStatus(documentId);
        const st = res?.data;
        if (!st) continue;

        const stage = st.processingStage || 'processing';
        const pct = Number(st.processingProgress ?? 0);
        const isIndexingDone = stage === 'completed' || (st.status || '').toLowerCase() === 'indexed';
        const isFailed = stage === 'failed' || (st.status || '').toLowerCase() === 'failed';

        const indexingLabel = isIndexingDone
          ? 'Done'
          : stage === 'indexing'
            ? `${pct}%`
            : stage === 'embedding'
              ? 'Embedding'
              : 'Waiting';

        updateItem(itemId, {
          status: isIndexingDone ? 'completed' : isFailed ? 'failed' : 'processing',
          stage,
          processingProgress: isIndexingDone ? 100 : pct,
          indexingLabel,
          ocrUsed: Boolean(st.ocrUsed),
          ocrPagesCount: Number(st.ocrPagesCount || 0),
          currentPage: st.currentPage || null,
          totalPages: st.totalPagesDetected || st.pages || null,
          ocrConfidence: st.ocrConfidence ?? null,
          error: isFailed ? st.errorMessage || 'Document processing failed.' : null,
        });

        if (isIndexingDone) return { completed: true, ocrUsed: Boolean(st.ocrUsed) };
        if (isFailed) return { completed: false, error: st.errorMessage };
      } catch {
        // tolerate brief poll hiccup
      }
    }
    updateItem(itemId, {
      status: 'failed',
      stage: 'failed',
      error: 'Processing status polling timed out. Check the Documents page or click Retry.',
    });
    return { completed: false, error: 'Polling timed out' };
  };

  const processSingleItem = async (item) => {
    if (item.tooLarge) return false;
    const ctrl = new AbortController();
    abortMapRef.current.set(item.id, ctrl);

    try {
      // Retry already-uploaded document directly via /retry without re-uploading bytes
      if (item.documentId && item.status === 'failed') {
        updateItem(item.id, {
          status: 'processing',
          stage: 'queued',
          processingProgress: 10,
          indexingLabel: 'Waiting',
          error: null,
        });
        await documentService.retryDocument(item.documentId, true);
        const res = await pollUntilDone(item.id, item.documentId);
        return Boolean(res.completed);
      }

      updateItem(item.id, {
        status: 'uploading',
        stage: 'uploaded',
        uploadProgress: 5,
        processingProgress: 0,
        indexingLabel: 'Waiting',
        error: null,
      });

      const uploadRes = await documentService.uploadDocument(
        item.file,
        (pct) => {
          updateItem(item.id, { uploadProgress: Math.max(5, Math.min(100, pct)) });
        },
        { asyncMode: true, signal: ctrl.signal }
      );

      abortMapRef.current.delete(item.id);
      const doc = uploadRes?.data;
      if (!doc?.id) throw new Error('Upload succeeded without returning a document ID.');

      if ((doc.status || '').toLowerCase() === 'indexed' || doc.processingStage === 'completed') {
        updateItem(item.id, {
          documentId: doc.id,
          status: 'completed',
          stage: 'completed',
          uploadProgress: 100,
          processingProgress: 100,
          indexingLabel: 'Done',
          ocrUsed: Boolean(doc.ocrUsed),
          ocrPagesCount: Number(doc.ocrPagesCount || 0),
          ocrConfidence: doc.ocrConfidence ?? null,
        });
        return true;
      }

      updateItem(item.id, {
        documentId: doc.id,
        status: 'processing',
        stage: doc.processingStage || 'queued',
        uploadProgress: 100,
        processingProgress: Number(doc.processingProgress || 12),
      });

      const pollOutcome = await pollUntilDone(item.id, doc.id);
      return Boolean(pollOutcome.completed);
    } catch (err) {
      abortMapRef.current.delete(item.id);
      if (err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError') {
        updateItem(item.id, { status: 'failed', stage: 'failed', error: 'Upload cancelled.' });
        return false;
      }
      const msg =
        err.response?.data?.message ||
        err.response?.data?.detail ||
        err.message ||
        'Upload failed. Please check network connection.';
      updateItem(item.id, {
        status: 'failed',
        stage: 'failed',
        indexingLabel: 'Stopped',
        error: msg,
      });
      return false;
    }
  };

  const handleStartUpload = async () => {
    const queue = items.filter((it) => it.status === 'queued' && !it.tooLarge);
    if (queue.length === 0) return;

    setIsRunning(true);
    let succeeded = 0;
    let failed = 0;

    for (const item of queue) {
      const ok = await processSingleItem(item);
      if (ok) succeeded += 1;
      else failed += 1;
    }

    setIsRunning(false);
    if (succeeded > 0) {
      onUploadComplete?.();
      toast.success(`Successfully indexed ${succeeded} document(s)`);
    }
    if (failed === 0 && succeeded > 0) {
      setItems([]);
      onClose();
    } else if (failed > 0) {
      toast.error(`${failed} document(s) need attention — inspect errors or click Retry.`);
    }
  };

  const handleRetryItem = async (itemId) => {
    const target = items.find((it) => it.id === itemId);
    if (!target || target.tooLarge) return;
    setIsRunning(true);
    const ok = await processSingleItem(target);
    setIsRunning(false);
    if (ok) {
      toast.success(`"${target.file.name}" indexed successfully`);
      onUploadComplete?.();
    }
  };

  const handleClose = () => {
    if (isRunning) return;
    setItems([]);
    onClose();
  };

  const queuedCount = items.filter((it) => it.status === 'queued' && !it.tooLarge).length;
  const completedCount = items.filter((it) => it.status === 'completed').length;
  const batchProgress =
    items.length === 0
      ? 0
      : Math.round(
          items.reduce((acc, it) => {
            if (it.status === 'completed') return acc + 100;
            if (it.tooLarge) return acc;
            return acc + Math.round(it.uploadProgress * 0.4 + it.processingProgress * 0.6);
          }, 0) / items.length
        );

  return (
    <AnimatePresence>
      {isOpen && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-xs"
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.96, y: 8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 6 }}
            transition={{ duration: 0.18 }}
            className="surface-elevated rounded-2xl max-w-xl w-full overflow-hidden flex flex-col max-h-[90vh]"
          >
            <div className="px-6 py-4 border-b border-borderSubtle flex items-center justify-between">
              <div>
                <h3 className="card-title">Upload Documents</h3>
                <p className="text-xs sm:text-sm text-inkMuted mt-0.5">
                  Streaming large-file upload, automatic OCR for scanned PDFs, and background indexing
                </p>
              </div>
              <button
                type="button"
                onClick={handleClose}
                disabled={isRunning}
                aria-label="Close upload modal"
                className="p-1.5 rounded-lg text-inkMuted hover:text-ink hover:bg-mutedSurface transition-colors disabled:opacity-40"
              >
                <X size={18} />
              </button>
            </div>

            <div className="p-6 space-y-4 overflow-y-auto flex-1">
              <div
                onDragEnter={handleDrag}
                onDragLeave={handleDrag}
                onDragOver={handleDrag}
                onDrop={handleDrop}
                onClick={() => !isRunning && fileInputRef.current?.click()}
                className={`relative overflow-hidden border-2 border-dashed rounded-xl p-6 sm:p-7 flex flex-col items-center justify-center text-center cursor-pointer transition-colors ${
                  dragActive
                    ? 'border-brand bg-brand/10'
                    : 'border-borderStrong surface-muted hover:border-brand/60'
                }`}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept=".pdf,.docx,.doc,.txt,.xlsx,.xls,.pptx,.ppt"
                  onChange={handleFileInput}
                  className="hidden"
                />

                <div className="w-11 h-11 rounded-xl bg-brand/15 text-brand flex items-center justify-center mb-2.5">
                  <UploadCloud size={22} />
                </div>
                <p className="text-sm font-semibold text-ink mb-1">
                  Drag & drop files here, or <span className="text-brand">browse</span>
                </p>
                <p className="text-xs text-inkSecondary">
                  Supports PDF, DOCX, DOC, PPTX, PPT, XLSX, XLS, and TXT up to{' '}
                  <strong className="text-ink">{maxSizeMb} MB</strong> per file
                </p>
                {ocrInfo?.available && (
                  <p className="mt-2 inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-brand/10 text-brand text-[11px] font-semibold">
                    <ScanText size={12} />
                    <span>Auto-OCR ready ({ocrInfo.effective_languages || 'eng+hin'} · English & Hindi)</span>
                  </p>
                )}
              </div>

              {/* Overall Batch Progress */}
              {items.length > 0 && (isRunning || completedCount > 0) && (
                <div className="space-y-1.5 p-3 rounded-xl surface-muted border border-borderSubtle text-xs">
                  <div className="flex items-center justify-between font-semibold text-ink">
                    <span>
                      Batch Progress ({completedCount}/{items.length} indexed)
                    </span>
                    <span className="font-mono text-brand">{batchProgress}%</span>
                  </div>
                  <div className="w-full h-1.5 rounded-full bg-surface overflow-hidden">
                    <div
                      className="h-1.5 rounded-full bg-brandSolid transition-all duration-300"
                      style={{ width: `${batchProgress}%` }}
                    />
                  </div>
                </div>
              )}

              {/* Per-File Queue & Live OCR Status */}
              {items.length > 0 && (
                <div className="space-y-2.5 max-h-64 overflow-y-auto pr-1">
                  <span className="text-[12px] font-semibold text-inkMuted block">
                    Queued Files ({items.length})
                  </span>
                  {items.map((item) => {
                    const isOcrActive = item.stage === 'ocr_processing';
                    const isDone = item.status === 'completed';
                    const isFailed = item.status === 'failed';
                    const stageLabel = STAGE_LABELS[item.stage] || 'Processing';
                    const pageHint =
                      item.currentPage && item.totalPages
                        ? ` (p.${item.currentPage}/${item.totalPages})`
                        : '';

                    return (
                      <div
                        key={item.id}
                        data-testid="upload-queue-item"
                        className={`p-3 rounded-xl border space-y-2 text-xs ${
                          isFailed
                            ? 'border-rose-500/35 bg-rose-500/6'
                            : isDone
                              ? 'border-emerald-500/35 bg-emerald-500/6'
                              : 'border-borderSubtle surface-panel'
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-start gap-2.5 min-w-0">
                            {isDone ? (
                              <CheckCircle2 size={16} className="text-emerald-500 flex-shrink-0 mt-0.5" />
                            ) : isFailed ? (
                              <AlertCircle size={16} className="text-rose-500 flex-shrink-0 mt-0.5" />
                            ) : item.status === 'uploading' || item.status === 'processing' ? (
                              <Loader2 size={16} className="text-brand animate-spin flex-shrink-0 mt-0.5" />
                            ) : (
                              <File size={16} className="text-brand flex-shrink-0 mt-0.5" />
                            )}
                            <div className="min-w-0">
                              <p className="font-semibold text-ink truncate">{item.file.name}</p>
                              <p className="text-[11px] text-inkMuted font-mono">
                                Size: {formatFileSize(item.file.size)}
                                {item.ocrUsed && isDone && (
                                  <span className="ml-2 text-brand font-sans font-semibold">
                                    OCR ({item.ocrPagesCount}p
                                    {item.ocrConfidence != null ? ` · ${Math.round(item.ocrConfidence)}% conf` : ''}
                                    )
                                  </span>
                                )}
                              </p>
                            </div>
                          </div>

                          <div className="flex items-center gap-1 flex-shrink-0">
                            {isFailed && !item.tooLarge && !isRunning && (
                              <button
                                type="button"
                                onClick={() => handleRetryItem(item.id)}
                                title="Retry processing"
                                className="inline-flex items-center gap-1 px-2 py-1 rounded-md btn-secondary text-[11px] font-semibold text-brand"
                              >
                                <RotateCw size={11} />
                                <span>Retry</span>
                              </button>
                            )}
                            {!isDone && (
                              <button
                                type="button"
                                onClick={() => removeOrCancelItem(item.id)}
                                title={item.status === 'uploading' ? 'Cancel upload' : 'Remove file'}
                                className="p-1 text-inkMuted hover:text-rose-500 rounded-md"
                              >
                                <X size={14} />
                              </button>
                            )}
                          </div>
                        </div>

                        {/* Granular Status Grid */}
                        <div className="grid grid-cols-3 gap-2 text-[11px] font-mono text-inkMuted">
                          <span>
                            Upload: <strong className="text-ink">{item.uploadProgress}%</strong>
                          </span>
                          <span className="truncate">
                            {isOcrActive ? 'OCR: ' : 'Stage: '}
                            <strong className={isFailed ? 'text-rose-500' : isDone ? 'text-emerald-600 dark:text-emerald-400' : 'text-brand'}>
                              {isOcrActive ? `${item.processingProgress}%${pageHint}` : stageLabel}
                            </strong>
                          </span>
                          <span className="text-right">
                            Indexing: <strong className="text-ink">{item.indexingLabel}</strong>
                          </span>
                        </div>

                        {/* Progress Bar */}
                        {(item.status === 'uploading' || item.status === 'processing') && (
                          <div className="w-full h-1.5 rounded-full surface-muted overflow-hidden">
                            <div
                              className="h-1.5 rounded-full bg-brandSolid transition-all duration-200"
                              style={{
                                width: `${
                                  item.status === 'uploading'
                                    ? item.uploadProgress
                                    : Math.max(8, item.processingProgress)
                                }%`,
                              }}
                            />
                          </div>
                        )}

                        {item.error && (
                          <p className="text-[11.5px] text-rose-600 dark:text-rose-400 leading-snug">
                            {item.error}
                          </p>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="px-6 py-3.5 border-t border-borderSubtle surface-muted flex items-center justify-end gap-2.5">
              <button
                type="button"
                onClick={handleClose}
                disabled={isRunning}
                className="px-4 py-2 rounded-lg text-sm font-semibold btn-secondary disabled:opacity-40"
              >
                {items.length > 0 && queuedCount === 0 && !isRunning ? 'Close' : 'Cancel'}
              </button>
              <button
                type="button"
                onClick={handleStartUpload}
                disabled={queuedCount === 0 || isRunning}
                className="px-4 py-2 rounded-lg btn-primary text-sm font-semibold disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-1.5"
              >
                <UploadCloud size={15} />
                <span>
                  {isRunning ? 'Processing...' : `Upload Documents (${queuedCount})`}
                </span>
              </button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
