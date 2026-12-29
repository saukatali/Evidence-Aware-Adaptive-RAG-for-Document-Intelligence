import { useState, useEffect } from 'react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from 'recharts';
import {
  TrendingUp,
  ShieldCheck,
  Zap,
  Target,
  FileCheck2,
  Layers,
  Award,
  Play,
} from 'lucide-react';
import { analyticsService } from '../services/analyticsService';
import { chatService } from '../services/chatService';
import { documentService } from '../services/documentService';
import { evidenceService } from '../services/evidenceService';
import QuestionsChart from '../components/charts/QuestionsChart';
import StatusBreakdown from '../components/charts/StatusBreakdown';
import { axisProps, gridProps, legendProps, tooltipProps } from '../components/charts/chartTheme';
import { documentsByFormat, questionsByDay, statusBreakdown } from '../utils/workspaceActivity';
import CountUpNumber from '../components/motion/CountUpNumber';
import { MetricSkeleton } from '../components/motion/SkeletonCard';
import toast from 'react-hot-toast';

export default function Analytics() {
  const [data, setData] = useState(null);
  const [records, setRecords] = useState({ sessions: [], documents: [], evidence: [] });
  const [loading, setLoading] = useState(true);
  const [benchK, setBenchK] = useState(5);
  const [benchUseLlm, setBenchUseLlm] = useState(false);
  const [benchRunning, setBenchRunning] = useState(false);
  const [benchResult, setBenchResult] = useState(null);

  const handleRunLiveBenchmark = async () => {
    setBenchRunning(true);
    try {
      const res = await analyticsService.runBenchmark({ k: benchK, useLlm: benchUseLlm });
      setBenchResult(res.data || res);
      toast.success('Retrieval evaluation completed successfully');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Benchmark run failed');
    } finally {
      setBenchRunning(false);
    }
  };

  useEffect(() => {
    let active = true;
    Promise.allSettled([
      analyticsService.getAnalytics(),
      chatService.getChatSessions(),
      documentService.getDocuments(),
      evidenceService.getEvidence({}),
    ]).then(([analytics, sessions, documents, evidence]) => {
      if (!active) return;
      const rows = (result) => (result.status === 'fulfilled' && result.value?.data) || [];
      if (analytics.status === 'fulfilled') setData(analytics.value.data || analytics.value);
      else toast.error('Could not load analytics');
      setRecords({ sessions: rows(sessions), documents: rows(documents), evidence: rows(evidence) });
      setLoading(false);
    });
    return () => {
      active = false;
    };
  }, []);

  const hasQuestions = (data?.totalQuestions ?? 0) > 0;
  const hasCitations = records.evidence.length > 0;
  const formats = documentsByFormat(records.documents);

  // The live benchmark measures three pipelines; the last one is EvidenceAI's own
  const measured = benchResult?.summary?.at(-1);
  const benchmarkCard = (label, icon, referenceValue, measuredValue) => ({
    label,
    icon,
    value: measured ? measuredValue : hasQuestions ? referenceValue : '—',
    sub: measured
      ? `Measured now, ${benchResult.casesEvaluated} test questions`
      : 'Reference value. Run the benchmark to measure',
  });
  const percent = (value) => `${(value * 100).toFixed(1)}%`;

  // /api/analytics returns fixed comparison figures; a benchmark run replaces them with measured ones
  const comparisonMetrics = [
    ['Precision', (row) => row.precisionAtK * 100],
    ['Recall', (row) => row.recallAtK * 100],
    ['MRR', (row) => row.mrr * 100],
    ['Faithfulness', (row) => row.faithfulness],
    ['Citation acc.', (row) => row.citationAccuracy],
  ];
  const comparison = measured
    ? {
        data: comparisonMetrics.map(([metric, read]) => ({
          metric,
          ...Object.fromEntries(benchResult.summary.map((row, i) => [`s${i}`, Math.round(read(row) * 10) / 10])),
        })),
        series: benchResult.summary.map((row, i) => [`s${i}`, row.system]),
      }
    : {
        data: data?.retrievalComparison || [],
        series: [
          ['sparse', 'Sparse BM25'],
          ['dense', 'Dense Semantic'],
          ['hybrid', 'EvidenceAI hybrid'],
        ],
      };
  const seriesColor = (index, count) =>
    index === count - 1 ? 'var(--chart-1)' : index === 0 ? 'var(--chart-3)' : 'var(--chart-2)';

  const statCards = [
    benchmarkCard('Retrieval precision', Target, `${data?.retrievalPrecision ?? 0}%`, percent(measured?.precisionAtK ?? 0)),
    benchmarkCard('Retrieval recall', Layers, `${data?.retrievalRecall ?? 0}%`, percent(measured?.recallAtK ?? 0)),
    benchmarkCard('Mean reciprocal rank', Award, data?.mrrScore ?? 0, (measured?.mrr ?? 0).toFixed(3)),
    { label: 'Faithfulness', value: hasCitations ? `${data?.faithfulnessScore ?? 0}%` : '—', sub: 'From your verified claims', icon: ShieldCheck },
    { label: 'Citation accuracy', value: hasCitations ? `${data?.citationAccuracy ?? 0}%` : '—', sub: 'Citations fully supported', icon: FileCheck2 },
    { label: 'Evidence coverage', value: hasQuestions ? `${data?.evidenceCoverage ?? 0}%` : '—', sub: 'Questions with sufficient evidence', icon: ShieldCheck },
    { label: 'Average response time', value: (hasQuestions && data?.avgResponseTime) || '—', sub: 'Per question', icon: Zap },
    { label: 'Questions asked', value: data?.totalQuestions ?? 0, sub: 'All time', icon: TrendingUp },
  ];

  return (
    <div className="space-y-6 pb-8">
      <div>
        <h1 className="page-title font-content">
          Analytics
        </h1>
        <p className="page-intro">
          How your workspace is used and how well answers hold up against their sources.
        </p>
      </div>

      {/* 8 KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        {loading
          ? [1, 2, 3, 4, 5, 6, 7, 8].map((n) => <MetricSkeleton key={n} />)
          : statCards.map((item) => {
              const Icon = item.icon;
              return (
                <div key={item.label} className="surface-panel rounded-xl p-4">
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="text-xs font-medium text-inkMuted">{item.label}</span>
                    <Icon size={15} className="text-brand flex-shrink-0" />
                  </div>
                  <div className="text-2xl sm:text-3xl font-semibold tracking-tight text-ink num-tabular">
                    <CountUpNumber value={item.value} duration={700} />
                  </div>
                  <p className="text-xs text-inkMuted mt-1">{item.sub}</p>
                </div>
              );
            })}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-7 surface-panel rounded-xl p-5 sm:p-6">
          <h2 className="card-title font-content">Activity this week</h2>
          <p className="text-xs text-inkMuted">Last seven days — questions, evidenced answers, and documents uploaded</p>
          <div className="h-64 mt-4">{!loading && <QuestionsChart data={questionsByDay(records.sessions, undefined, records.documents)} />}</div>
        </section>

        <section className="lg:col-span-5 surface-panel rounded-xl p-5 sm:p-6">
          <h2 className="card-title font-content">Claims by evidence status</h2>
          <p className="text-xs text-inkMuted">Every claim verified in your workspace</p>
          <div className="mt-6">{!loading && <StatusBreakdown breakdown={statusBreakdown(records.evidence)} />}</div>
        </section>

        <section className="lg:col-span-7 surface-panel rounded-xl p-5 sm:p-6">
          <h2 className="card-title font-content">Retrieval methods compared</h2>
          <p className="text-xs text-inkMuted">
            {measured
              ? `Measured by your last benchmark run, top ${benchResult.k} passages`
              : 'Reference figures supplied by the backend, not measured on your documents. Run the benchmark below to replace them.'}
          </p>
          <div className="h-72 mt-4">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={comparison.data} margin={{ top: 8, right: 4, left: -18, bottom: 0 }} barGap={2}>
                <CartesianGrid {...gridProps} />
                <XAxis dataKey="metric" {...axisProps} />
                <YAxis {...axisProps} axisLine={false} domain={[0, 100]} />
                <Tooltip {...tooltipProps} />
                <Legend {...legendProps} />
                {comparison.series.map(([key, name], i) => (
                  <Bar
                    key={key}
                    dataKey={key}
                    name={name}
                    fill={seriesColor(i, comparison.series.length)}
                    radius={[4, 4, 0, 0]}
                    maxBarSize={22}
                    isAnimationActive={false}
                  />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="lg:col-span-5 surface-panel rounded-xl p-5 sm:p-6">
          <h2 className="card-title font-content">Documents by format</h2>
          <p className="text-xs text-inkMuted">{records.documents.length} in your workspace</p>
          <div className="h-72 mt-4">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={formats} margin={{ top: 22, right: 4, left: -22, bottom: 0 }}>
                <CartesianGrid {...gridProps} />
                <XAxis dataKey="format" {...axisProps} />
                <YAxis {...axisProps} axisLine={false} allowDecimals={false} />
                <Tooltip {...tooltipProps} />
                <Bar
                  dataKey="count"
                  name="Documents"
                  fill="var(--chart-1)"
                  radius={[4, 4, 0, 0]}
                  maxBarSize={36}
                  isAnimationActive={false}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>

      {/* Live Reproducible SAGE-RAG Evaluation Benchmark Harness */}
      <div className="surface-panel rounded-2xl p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-borderSubtle pb-3">
          <div>
            <h3 className="card-title">
              Retrieval Benchmark Evaluation
            </h3>
            <p className="text-xs sm:text-sm text-inkMuted mt-0.5">
              Compare Dense Semantic, Hybrid Retrieval, and Evidence-Aware Verification live on the labeled evaluation dataset.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-xs text-inkSecondary cursor-pointer px-2 py-1 rounded-lg surface-muted border border-borderSubtle">
              <input
                type="checkbox"
                checked={benchUseLlm}
                onChange={(e) => setBenchUseLlm(e.target.checked)}
                className="rounded border-borderStrong"
              />
              <span>Live Gemini LLM</span>
            </label>
            <select
              value={benchK}
              onChange={(e) => setBenchK(Number(e.target.value))}
              className="input-field rounded-lg px-2.5 py-1.5 text-xs font-mono font-semibold"
            >
              <option value={3}>Top-K = 3</option>
              <option value={5}>Top-K = 5</option>
              <option value={7}>Top-K = 7</option>
            </select>
            <button
              type="button"
              disabled={benchRunning}
              onClick={handleRunLiveBenchmark}
              className="px-4 py-1.5 rounded-lg btn-primary text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-50"
            >
              <Play size={13} />
              <span>{benchRunning ? 'Evaluating...' : 'Run Live Benchmark'}</span>
            </button>
          </div>
        </div>

        {!benchResult ? (
          <div className="p-6 text-center text-xs text-inkMuted surface-muted rounded-xl">
            Click <strong>Run Live Benchmark</strong> above to compute live Precision@K, Recall@K, MRR, nDCG@K, Citation Accuracy, Faithfulness, and latency measurements.
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] font-mono text-inkMuted">
              <span>Dataset: {benchResult.datasetName}</span>
              <span>
                Queries Evaluated: {benchResult.casesEvaluated} • K={benchResult.k} • Synthesis:{' '}
                {benchResult.synthesisMode || (benchResult.geminiConfigured ? 'gemini_llm' : 'deterministic_citation_grounded')}
              </span>
            </div>

            <div className="overflow-x-auto rounded-xl border border-borderSubtle">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="surface-muted border-b border-borderSubtle text-[12px] font-semibold text-inkMuted">
                    <th className="py-2.5 px-3">Pipeline System</th>
                    <th className="py-2.5 px-3">Precision@{benchResult.k}</th>
                    <th className="py-2.5 px-3">Recall@{benchResult.k}</th>
                    <th className="py-2.5 px-3">MRR</th>
                    <th className="py-2.5 px-3">nDCG@{benchResult.k}</th>
                    <th className="py-2.5 px-3">Citation Acc.</th>
                    <th className="py-2.5 px-3">Faithfulness</th>
                    <th className="py-2.5 px-3">Ret. (ms)</th>
                    <th className="py-2.5 px-3">E2E (ms)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-borderSubtle font-mono">
                  {(benchResult.summary || []).map((row) => (
                    <tr key={row.system} className="hover:bg-mutedSurface/40">
                      <td className="py-2.5 px-3 font-sans font-semibold text-ink">
                        {row.system}
                      </td>
                      <td className="py-2.5 px-3 text-ink">{(row.precisionAtK * 100).toFixed(1)}%</td>
                      <td className="py-2.5 px-3 text-ink">{(row.recallAtK * 100).toFixed(1)}%</td>
                      <td className="py-2.5 px-3 text-brand font-bold">{row.mrr.toFixed(3)}</td>
                      <td className="py-2.5 px-3 text-inkSecondary font-bold">{row.ndcgAtK.toFixed(3)}</td>
                      <td className="py-2.5 px-3 text-ink">{row.citationAccuracy}%</td>
                      <td className="py-2.5 px-3 text-emerald-500 font-bold">{row.faithfulness}%</td>
                      <td className="py-2.5 px-3 text-inkMuted">{row.avgRetrievalLatencyMs} ms</td>
                      <td className="py-2.5 px-3 text-inkMuted">{row.avgE2eResponseTimeMs} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
