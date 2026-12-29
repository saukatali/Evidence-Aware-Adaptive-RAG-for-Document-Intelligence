import { useState, useEffect } from 'react';
import {
  Download,
  FileText,
  ShieldCheck,
  MessageSquare,
  GitMerge,
  CheckCircle2,
} from 'lucide-react';
import { documentService } from '../services/documentService';
import { chatService } from '../services/chatService';
import { exportService } from '../services/exportService';
import { VERIFICATION_STATUSES } from '../utils/evidenceStatus';
import toast from 'react-hot-toast';

const REPORT_TYPES = [
  {
    id: 'evidence_audit',
    title: 'Evidence Verification & Citation Audit',
    desc: 'Export claims, verification labels, similarity scores, and exact source passages.',
    icon: ShieldCheck,
    formats: ['pdf', 'docx', 'csv'],
  },
  {
    id: 'chat_session',
    title: 'Research Session Transcript & Proof',
    desc: 'Export Q&A turns with inline citation mappings and verified evidence excerpts.',
    icon: MessageSquare,
    formats: ['pdf', 'docx', 'csv'],
  },
  {
    id: 'corpus_inventory',
    title: 'Corpus Inventory & Intelligence Ledger',
    desc: 'Export indexed document sizes, page counts, chunk counts, and summaries.',
    icon: FileText,
    formats: ['pdf', 'docx', 'csv'],
  },
  {
    id: 'research_compare',
    title: 'Cross-Document Comparison Report',
    desc: 'Compare 2+ documents live and package synthesis, coverage score, and contradictions.',
    icon: GitMerge,
    formats: ['pdf', 'docx', 'csv'],
  },
];

export default function ExportCenter() {
  const [reportType, setReportType] = useState('evidence_audit');
  const [format, setFormat] = useState('pdf');

  const [documents, setDocuments] = useState([]);
  const [sessions, setSessions] = useState([]);

  const [selectedChatId, setSelectedChatId] = useState('');
  const [selectedDocId, setSelectedDocId] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [compareDocIds, setCompareDocIds] = useState([]);
  const [compareTopic, setCompareTopic] = useState('');
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    Promise.allSettled([documentService.getDocuments(), chatService.getChatSessions()]).then(
      ([docRes, chatRes]) => {
        if (docRes.status === 'fulfilled') {
          const docs = docRes.value?.data || [];
          setDocuments(docs);
          if (docs.length >= 2) {
            setCompareDocIds([docs[0].id, docs[1].id]);
          }
        }
        if (chatRes.status === 'fulfilled') {
          const chats = chatRes.value?.data || [];
          setSessions(chats);
          if (chats.length > 0) {
            setSelectedChatId(chats[0].id);
          }
        }
      }
    );
  }, []);

  const toggleCompareDoc = (id) => {
    setCompareDocIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const handleGenerateAndDownload = async (e) => {
    e.preventDefault();
    if (reportType === 'chat_session' && !selectedChatId) {
      toast.error('Please select a chat session to export.');
      return;
    }
    if (reportType === 'research_compare' && compareDocIds.length < 2) {
      toast.error('Select at least 2 documents for a cross-document comparison report.');
      return;
    }

    setDownloading(true);
    try {
      const filename = await exportService.downloadReport({
        reportType,
        format,
        chatId: reportType === 'chat_session' ? selectedChatId : null,
        documentId: reportType === 'evidence_audit' ? selectedDocId : null,
        documentIds: reportType === 'research_compare' ? compareDocIds : null,
        statusFilter: reportType === 'evidence_audit' ? statusFilter : null,
        topic: reportType === 'research_compare' ? compareTopic : null,
      });
      toast.success(`Generated & downloaded ${filename}`);
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to generate deliverable');
    } finally {
      setDownloading(false);
    }
  };

  const activeSpec = REPORT_TYPES.find((r) => r.id === reportType);

  return (
    <div className="space-y-6 pb-8">
      <div>
        <h1 className="page-title font-content">
          Export Center
        </h1>
        <p className="page-intro">
          Generate verifiable PDF, DOCX, and CSV deliverables directly from your indexed documents, research sessions, and evidence records.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left: Deliverable Type Selector (7 cols) */}
        <div className="lg:col-span-7 grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          {REPORT_TYPES.map((item) => {
            const Icon = item.icon;
            const selected = reportType === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setReportType(item.id)}
                className={`text-left p-5 rounded-xl border transition-colors space-y-2.5 ${
                  selected
                    ? 'border-brand bg-brand/10'
                    : 'surface-panel surface-interactive'
                }`}
              >
                <div className="flex items-center justify-between">
                  <div className="w-9 h-9 rounded-lg bg-brand/12 text-brand flex items-center justify-center">
                    <Icon size={17} />
                  </div>
                  {selected && <CheckCircle2 size={16} className="text-brand" />}
                </div>
                <h3 className={`text-[15px] font-semibold text-ink leading-snug ${item.title === 'Evidence Verification & Citation Audit' ? 'font-content' : ''}`}>{item.title}</h3>
                <p className="text-xs text-inkMuted leading-relaxed">{item.desc}</p>
                <div className="flex items-center gap-1.5 pt-1">
                  {item.formats.map((f) => (
                    <span
                      key={f}
                      className="px-2 py-0.5 rounded font-mono text-xs font-semibold uppercase surface-muted text-inkSecondary"
                    >
                      {f}
                    </span>
                  ))}
                </div>
              </button>
            );
          })}
        </div>

        {/* Right: Report Parameter Builder & Download (5 cols) */}
        <form
          onSubmit={handleGenerateAndDownload}
          className="lg:col-span-5 surface-panel rounded-2xl p-6 space-y-5"
        >
          <div className="border-b border-borderSubtle pb-3">
            <span className="text-[12px] font-semibold text-brand font-content">
              Deliverable Builder
            </span>
            <h2 className="card-title font-content mt-0.5">
              {activeSpec?.title}
            </h2>
          </div>

          {/* Output Format Switch */}
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-inkSecondary block">Export Format</label>
            <div className="grid grid-cols-3 gap-2">
              {['pdf', 'docx', 'csv'].map((fmt) => (
                <button
                  key={fmt}
                  type="button"
                  onClick={() => setFormat(fmt)}
                  className={`py-2 rounded-lg font-mono text-xs font-bold uppercase transition-colors ${
                    format === fmt ? 'btn-primary' : 'btn-secondary'
                  }`}
                >
                  {fmt}
                </button>
              ))}
            </div>
          </div>

          {/* Dynamic Scope Parameters */}
          {reportType === 'chat_session' && (
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-inkSecondary block">
                Research Session
              </label>
              <select
                value={selectedChatId}
                onChange={(e) => setSelectedChatId(e.target.value)}
                className="w-full px-3 py-2 rounded-lg input-field text-xs"
              >
                {sessions.length === 0 && <option value="">No sessions recorded</option>}
                {sessions.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.title} ({s.messages?.length || 0} msgs)
                  </option>
                ))}
              </select>
            </div>
          )}

          {reportType === 'evidence_audit' && (
            <div className="space-y-3">
              <div>
                <label className="text-xs font-semibold text-inkSecondary block mb-1">
                  Document Filter
                </label>
                <select
                  value={selectedDocId}
                  onChange={(e) => setSelectedDocId(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg input-field text-xs"
                >
                  <option value="all">All Documents</option>
                  {documents.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-xs font-semibold text-inkSecondary block mb-1">
                  Verification Status
                </label>
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg input-field text-xs"
                >
                  <option value="all">All Statuses</option>
                  {VERIFICATION_STATUSES.map((st) => (
                    <option key={st} value={st}>
                      {st}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}

          {reportType === 'research_compare' && (
            <div className="space-y-3">
              <div>
                <label className="text-xs font-semibold text-inkSecondary block mb-1.5">
                  Documents to Compare (select 2+)
                </label>
                <div className="max-h-36 overflow-y-auto space-y-1.5 p-2 rounded-lg surface-muted">
                  {documents.map((d) => (
                    <label key={d.id} className="flex items-center gap-2 text-xs cursor-pointer">
                      <input
                        type="checkbox"
                        checked={compareDocIds.includes(d.id)}
                        onChange={() => toggleCompareDoc(d.id)}
                        className="rounded"
                      />
                      <span className="truncate text-ink">{d.name}</span>
                    </label>
                  ))}
                </div>
              </div>
              <div>
                <label className="text-xs font-semibold text-inkSecondary block mb-1">
                  Comparison Topic
                </label>
                <input
                  type="text"
                  value={compareTopic}
                  onChange={(e) => setCompareTopic(e.target.value)}
                  placeholder="Optional inquiry focus..."
                  className="w-full px-3 py-2 rounded-lg input-field text-xs"
                />
              </div>
            </div>
          )}

          <button
            type="submit"
            disabled={downloading}
            className="w-full py-2.5 px-4 rounded-lg btn-primary text-xs font-semibold flex items-center justify-center gap-2 disabled:opacity-50"
          >
            <Download size={15} />
            <span>
              {downloading ? 'Generating Deliverable...' : `Generate & Download ${format.toUpperCase()}`}
            </span>
          </button>
        </form>
      </div>
    </div>
  );
}

