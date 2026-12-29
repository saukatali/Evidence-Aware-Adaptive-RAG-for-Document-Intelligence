import { useState, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  UploadCloud,
  Sparkles,
  ShieldCheck,
  ArrowRight,
  GitBranch,
  AlertTriangle,
  Download,
  Search,
} from 'lucide-react';
import { documentService } from '../services/documentService';
import { analyticsService } from '../services/analyticsService';
import { chatService } from '../services/chatService';
import { evidenceService } from '../services/evidenceService';
import api from '../services/api';
import StatusBadge from '../components/common/StatusBadge';
import EvidenceBadge from '../components/common/EvidenceBadge';
import CorpusMap from '../components/documents/CorpusMap';
import QuestionsChart from '../components/charts/QuestionsChart';
import StatusBreakdown from '../components/charts/StatusBreakdown';
import UploadModal from '../components/documents/UploadModal';
import AdaptivePipelineModal from '../components/common/AdaptivePipelineModal';
import CountUpNumber from '../components/motion/CountUpNumber';
import { MetricSkeleton } from '../components/motion/SkeletonCard';
import { questionsByDay, statusBreakdown } from '../utils/workspaceActivity';
import { useAuth } from '../context/AuthContext';
import toast from 'react-hot-toast';

export default function Dashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();

  const [documents, setDocuments] = useState([]);
  const [corpusInsights, setCorpusInsights] = useState(null);
  const [stats, setStats] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [evidence, setEvidence] = useState([]);
  const [healthMeta, setHealthMeta] = useState(null);
  const [isLoading, setIsLoading] = useState(true);

  const [isUploadOpen, setIsUploadOpen] = useState(false);
  const [isPipelineOpen, setIsPipelineOpen] = useState(false);

  const loadDashboard = async () => {
    setIsLoading(true);
    try {
      const [docsRes, insightsRes, analyticsRes, chatRes, evRes, healthRes] =
        await Promise.allSettled([
          documentService.getDocuments(),
          documentService.getCorpusInsights(),
          analyticsService.getAnalytics(),
          chatService.getChatSessions(),
          evidenceService.getEvidence({}),
          api.get('/api/health'),
        ]);

      if (docsRes.status === 'fulfilled') {
        setDocuments(docsRes.value?.data || []);
      }
      if (insightsRes.status === 'fulfilled') {
        setCorpusInsights(insightsRes.value?.data || null);
      }
      if (analyticsRes.status === 'fulfilled') {
        setStats(analyticsRes.value?.data || analyticsRes.value || null);
      }
      if (chatRes.status === 'fulfilled') {
        setSessions(chatRes.value?.data || []);
      }
      if (evRes.status === 'fulfilled') {
        setEvidence(evRes.value?.data || []);
      }
      if (healthRes.status === 'fulfilled') {
        setHealthMeta(healthRes.value?.data?.data || null);
      }
    } catch (err) {
      console.error('Dashboard load error:', err);
      toast.error('Could not load the dashboard');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (user) {
      loadDashboard();
    }
  }, [user]);

  const geminiLive = Boolean(healthMeta?.models?.gemini_configured);
  const duplicatesCount = corpusInsights?.duplicates?.length || 0;
  const failedDocs = documents.filter((d) => (d.status || '').toLowerCase() === 'failed');
  const hasQuestions = (stats?.totalQuestions ?? 0) > 0;
  const breakdown = statusBreakdown(evidence);

  // Coverage and latency are averages over past questions, so before the first one there is no value
  const kpiItems = [
    {
      label: 'Indexed documents',
      value: corpusInsights?.totalIndexed ?? stats?.totalDocuments ?? documents.length,
      hint: `${documents.length} in your workspace`,
    },
    {
      label: 'Research inquiries',
      value: stats?.totalQuestions ?? 0,
      hint: `Across ${sessions.length} ${sessions.length === 1 ? 'session' : 'sessions'}`,
    },
    {
      label: 'Evidence coverage',
      value: hasQuestions && stats?.evidenceCoverage != null ? `${stats.evidenceCoverage}%` : '—',
      hint: hasQuestions ? 'Questions with sufficient evidence' : 'Available after your first question',
    },
    {
      label: 'Average retrieval latency',
      value: (hasQuestions && stats?.avgResponseTime) || '—',
      hint: hasQuestions ? 'Per question' : 'Available after your first question',
    },
  ];

  return (
    <div className="space-y-6 pb-8">
      <header className="flex flex-col lg:flex-row lg:items-end justify-between gap-5">
        <div>
          <h1 className="page-title font-content">Welcome back, {user?.name?.split(' ')[0] || 'Researcher'}</h1>
          {!isLoading && (
            <p className="mt-2 flex items-center gap-2 text-sm text-inkMuted">
              <span
                className={`flex-none w-2 h-2 rounded-full ${healthMeta ? (geminiLive ? 'bg-emerald-500' : 'bg-amber-500') : 'bg-rose-500'}`}
                aria-hidden="true"
              />
              {!healthMeta
                ? 'Service status unavailable'
                : geminiLive
                  ? `Gemini connected (${healthMeta.models.gemini_model})`
                  : 'Gemini not configured; answers are assembled from your source passages'}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => setIsPipelineOpen(true)}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg btn-secondary text-sm font-medium"
          >
            <GitBranch size={16} className="text-inkMuted" />
            <span>Retrieval pipeline</span>
          </button>
          <button
            type="button"
            onClick={() => navigate('/assistant')}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg btn-secondary text-sm font-medium"
          >
            <Sparkles size={16} className="text-brand" />
            <span>Ask a question</span>
          </button>
          <button
            type="button"
            onClick={() => setIsUploadOpen(true)}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg btn-primary text-sm font-medium"
          >
            <UploadCloud size={16} />
            <span>Add documents</span>
          </button>
        </div>
      </header>

      <section aria-label="Key figures" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {isLoading
          ? [1, 2, 3, 4].map((i) => <MetricSkeleton key={i} />)
          : kpiItems.map((kpi) => (
              <div key={kpi.label} className="surface-panel rounded-xl p-5">
                <p className="text-sm text-inkMuted">{kpi.label}</p>
                <p className="mt-2 text-[30px] leading-none font-semibold tracking-tight text-ink num-tabular">
                  <CountUpNumber value={kpi.value} duration={600} />
                </p>
                <p className="mt-3 text-xs text-inkMuted">{kpi.hint}</p>
              </div>
            ))}
      </section>

      {(duplicatesCount > 0 || failedDocs.length > 0) && (
        <section aria-label="Needs attention" className="grid gap-3 md:grid-cols-2">
          {duplicatesCount > 0 && (
            <Link to="/documents" className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 flex items-start gap-3">
              <AlertTriangle size={17} className="text-amber-500 flex-shrink-0 mt-0.5" />
              <span className="text-sm text-inkSecondary">
                <strong className="block font-medium text-ink">
                  {duplicatesCount} possible duplicate {duplicatesCount === 1 ? 'pair' : 'pairs'}
                </strong>
                Review them so the same passage isn’t cited twice.
              </span>
            </Link>
          )}
          {failedDocs.length > 0 && (
            <Link to="/documents" className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 flex items-start gap-3">
              <AlertTriangle size={17} className="text-rose-500 flex-shrink-0 mt-0.5" />
              <span className="text-sm text-inkSecondary">
                <strong className="block font-medium text-ink">
                  {failedDocs.length} {failedDocs.length === 1 ? 'document' : 'documents'} failed to process
                </strong>
                Open Documents to see why.
              </span>
            </Link>
          )}
        </section>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch">
        <Panel className="lg:col-span-7" title="Activity this week">
          <div className="h-60">{!isLoading && <QuestionsChart data={questionsByDay(sessions, undefined, documents)} />}</div>
        </Panel>
        <Panel className="lg:col-span-5" title="Claims by evidence status" link={{ to: '/evidence', label: 'Open verification' }}>
          {!isLoading && <StatusBreakdown breakdown={breakdown} />}
        </Panel>

        <Panel className="lg:col-span-7" title="Recent evidence" link={{ to: '/evidence', label: 'View all' }}>
          {evidence.length === 0 ? (
            <Empty>Cited passages appear here once you ask a question about your documents.</Empty>
          ) : (
            <ul className="divide-y divide-borderSubtle">
              {evidence.slice(0, 4).map((ev) => (
                <li key={ev.id}>
                  <Link to="/evidence" className="block py-3.5 group">
                    <span className="flex items-center justify-between gap-3">
                      <span className="text-sm font-medium text-ink truncate group-hover:text-brand transition-colors">
                        {ev.documentName}
                      </span>
                      <EvidenceBadge status={ev.status} size="sm" />
                    </span>
                    <span className="mt-1.5 text-sm text-inkMuted line-clamp-2">
                      {/^Grounded claim derived from passage/.test(ev.claim || '') ? ev.passage : ev.claim}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel className="lg:col-span-5" title="Recently uploaded" link={{ to: '/documents', label: 'View all' }}>
          {documents.length === 0 ? (
            <Empty>No documents yet. Add a PDF, Word, PowerPoint, Excel or text file to begin.</Empty>
          ) : (
            <ul className="divide-y divide-borderSubtle">
              {documents.slice(0, 5).map((doc) => (
                <li key={doc.id}>
                  <Link to={`/documents/${doc.id}`} className="flex items-center justify-between gap-3 py-3 group">
                    <span className="min-w-0">
                      <span className="block text-sm font-medium text-ink truncate group-hover:text-brand transition-colors">
                        {doc.name}
                      </span>
                      <span className="block text-xs text-inkMuted">
                        {doc.type?.toUpperCase()}, {doc.chunks || 0} {doc.chunks === 1 ? 'passage' : 'passages'}
                      </span>
                    </span>
                    <StatusBadge status={doc.status} />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel className="lg:col-span-7" title="Recent research" link={{ to: '/history', label: 'View all' }}>
          {sessions.length === 0 ? (
            <Empty>Your conversations with the assistant are saved here.</Empty>
          ) : (
            <ul className="divide-y divide-borderSubtle">
              {sessions.slice(0, 5).map((s) => (
                <li key={s.id}>
                  <Link
                    to={`/assistant?chatId=${encodeURIComponent(s.id)}`}
                    className="flex items-center justify-between gap-4 py-3.5 group"
                  >
                    <span className="min-w-0">
                      <span className="block text-sm font-medium text-ink truncate group-hover:text-brand transition-colors">
                        {s.title}
                      </span>
                      <span className="block text-xs text-inkMuted truncate">
                        {s.documentName || 'All Documents'}, {s.messages?.length || 0} messages
                      </span>
                    </span>
                    <span className="text-xs text-inkMuted whitespace-nowrap">{s.createdAt?.split(' ')[0]}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel className="lg:col-span-5" title="How your documents relate">
          {!isLoading && (
            <CorpusMap documents={documents} relationships={corpusInsights?.relationships || []} />
          )}
        </Panel>
      </div>

      <nav aria-label="Quick actions" className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        {[
          { label: 'Search everything', icon: Search, to: '/search' },
          { label: 'Compare documents', icon: ShieldCheck, to: '/evidence' },
          { label: 'Export a report', icon: Download, to: '/exports' },
        ].map(({ label, icon: Icon, to }) => (
          <Link
            key={to}
            to={to}
            className="surface-panel surface-interactive rounded-xl px-5 py-4 flex items-center gap-3 text-sm font-medium text-ink"
          >
            <Icon size={17} className="text-brand" />
            <span>{label}</span>
            <ArrowRight size={15} className="ml-auto text-inkMuted" />
          </Link>
        ))}
      </nav>

      <UploadModal isOpen={isUploadOpen} onClose={() => setIsUploadOpen(false)} onUploadComplete={loadDashboard} />
      <AdaptivePipelineModal isOpen={isPipelineOpen} onClose={() => setIsPipelineOpen(false)} />
    </div>
  );
}

function Panel({ title, link, className = '', children }) {
  return (
    <section className={`surface-panel rounded-xl p-5 sm:p-6 min-w-0 ${className}`}>
      <div className="flex items-baseline justify-between gap-3 mb-4">
        <h2 className="card-title font-content">{title}</h2>
        {link && (
          <Link to={link.to} className="text-sm text-brand hover:underline underline-offset-4 whitespace-nowrap">
            {link.label}
          </Link>
        )}
      </div>
      {children}
    </section>
  );
}

function Empty({ children }) {
  return <p className="py-8 text-center text-sm text-inkMuted">{children}</p>;
}
