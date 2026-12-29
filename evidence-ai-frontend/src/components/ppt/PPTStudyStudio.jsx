import { useState } from 'react';
import {
  Sparkles,
  BookOpen,
  GitMerge,
  HelpCircle,
  GraduationCap,
  Network,
  Mic,
  FileText,
  ArrowRight,
  CheckCircle2,
  XCircle,
} from 'lucide-react';
import { documentService } from '../../services/documentService';
import toast from 'react-hot-toast';

const STUDY_TASKS = [
  { id: 'research_summary', label: 'Research Summary', icon: FileText },
  { id: 'cross_slide_compare', label: 'Cross-Slide Compare', icon: GitMerge },
  { id: 'concept_explain', label: 'Concept Explanations', icon: BookOpen },
  { id: 'quiz', label: 'Slide Quiz', icon: HelpCircle },
  { id: 'exam_prep', label: 'Exam Prep Flashcards', icon: GraduationCap },
  { id: 'mind_map', label: 'Auto Mind Map', icon: Network },
  { id: 'rehearsal', label: 'Presentation Rehearsal', icon: Mic },
];

export default function PPTStudyStudio({ documentId, onSelectSlide }) {
  const [task, setTask] = useState('research_summary');
  const [topic, setTopic] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [quizAnswers, setQuizAnswers] = useState({});

  const handleRunTask = async (selectedTask = task) => {
    setTask(selectedTask);
    setLoading(true);
    setQuizAnswers({});
    try {
      const res = await documentService.runPptStudy({
        documentId,
        task: selectedTask,
        topic: topic.trim() || undefined,
        numQuestions: 5,
      });
      setResult(res.data || res);
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Could not generate slide study output');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="surface-panel rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="card-title flex items-center gap-1.5">
              <Sparkles size={15} className="text-brand" />
              Slide Research &amp; Study Studio
            </h3>
            <p className="text-xs sm:text-sm text-inkMuted mt-0.5">
              Every comparison, quiz item, mind map, flashcard, and rehearsal cue preserves exact source slide provenance.
            </p>
          </div>
          {result && (
            <div className="flex items-center gap-2">
              {result.engineInfo && (
                <span
                  title={result.engineInfo.fallback_reason || ''}
                  className={`text-[12px] font-mono font-bold px-2 py-0.5 rounded-md border ${
                    result.engineInfo.fallback_used
                      ? 'text-amber-500 bg-amber-500/10 border-amber-500/30'
                      : 'text-brand bg-brand/10 border-brand/30'
                  }`}
                >
                  {result.engineInfo.fallback_used ? 'Fallback Mode' : result.engineInfo.model}
                </span>
              )}
              <span className="text-[12px] font-mono font-bold text-emerald-500 bg-emerald-500/12 border border-emerald-500/25 px-2.5 py-0.5 rounded-md">
                Faithfulness: {result.faithfulness ?? 0}%
              </span>
            </div>
          )}
        </div>

        {/* Task Selector Pills */}
        <div className="flex flex-wrap gap-1.5">
          {STUDY_TASKS.map((t) => {
            const Icon = t.icon;
            const active = task === t.id;
            return (
              <button
                key={t.id}
                type="button"
                disabled={loading}
                onClick={() => handleRunTask(t.id)}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold inline-flex items-center gap-1.5 transition-colors ${
                  active ? 'btn-primary' : 'btn-secondary'
                }`}
              >
                <Icon size={13} />
                <span>{t.label}</span>
              </button>
            );
          })}
        </div>

        {/* Optional Topic Filter */}
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            type="text"
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="Optional focus topic or keyword (leave blank to synthesize whole deck)..."
            className="flex-1 px-3.5 py-2 rounded-lg input-field text-xs"
          />
          <button
            type="button"
            disabled={loading}
            onClick={() => handleRunTask(task)}
            className="px-4 py-2 rounded-lg btn-primary text-xs font-semibold disabled:opacity-50"
          >
            {loading ? 'Synthesizing...' : 'Generate From Slides'}
          </button>
        </div>
      </div>

      {!result && !loading && (
        <div className="surface-panel rounded-xl p-8 text-center text-xs text-inkMuted">
          Choose a PPT Research or Education workflow above to generate slide-cited artifacts.
        </div>
      )}

      {result && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-8 space-y-3">
            {/* Interactive Quiz View */}
            {result.task === 'quiz' && Array.isArray(result.items) && result.items.length > 0 && (
              <div className="space-y-3">
                {result.items.map((q) => {
                  const chosen = quizAnswers[q.questionNumber];
                  return (
                    <div key={q.questionNumber} className="surface-panel rounded-xl p-4 space-y-2.5 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-bold text-brand">
                          Question {q.questionNumber} • Slide {q.slideNumber}
                        </span>
                        <button
                          type="button"
                          onClick={() => onSelectSlide?.(q.slideNumber, q.elementId || '')}
                          className="text-[12px] font-semibold text-brand hover:underline inline-flex items-center gap-1"
                        >
                          <span>Inspect Slide {q.slideNumber}</span>
                          <ArrowRight size={11} />
                        </button>
                      </div>
                      <p className="font-semibold text-ink text-sm">{q.question}</p>
                      <div className="space-y-1.5">
                        {q.options.map((opt, oi) => {
                          const isChosen = chosen === opt;
                          const isCorrect = opt === q.correctAnswer;
                          let cls = 'surface-muted border-borderSubtle text-inkSecondary hover:border-brand/40';
                          if (chosen) {
                            if (isCorrect) cls = 'bg-emerald-500/12 border-emerald-500/40 text-ink';
                            else if (isChosen) cls = 'bg-rose-500/12 border-rose-500/40 text-ink';
                          }
                          return (
                            <button
                              key={oi}
                              type="button"
                              onClick={() =>
                                setQuizAnswers((prev) => ({ ...prev, [q.questionNumber]: opt }))
                              }
                              className={`w-full text-left p-2.5 rounded-lg border flex items-center justify-between gap-2 transition-colors ${cls}`}
                            >
                              <span>{opt}</span>
                              {chosen && isCorrect && <CheckCircle2 size={14} className="text-emerald-500 flex-shrink-0" />}
                              {chosen && isChosen && !isCorrect && <XCircle size={14} className="text-rose-500 flex-shrink-0" />}
                            </button>
                          );
                        })}
                      </div>
                      {chosen && (
                        <p className="text-[12px] text-inkMuted bg-canvas p-2 rounded-md border border-borderSubtle">
                          {q.explanation} {q.citationRef}
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
            )}

            {/* Mind Map View */}
            {result.task === 'mind_map' && result.mindMap && (
              <div className="surface-panel rounded-xl p-5 space-y-4">
                <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-brand/15 border border-brand/30 text-xs font-bold text-brand">
                  <Network size={14} />
                  <span>{result.mindMap.root}</span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pl-3 border-l-2 border-brand/30">
                  {(result.mindMap.branches || []).map((b) => (
                    <div key={b.slideNumber} className="surface-muted rounded-lg p-3 border border-borderSubtle space-y-2">
                      <button
                        type="button"
                        onClick={() => onSelectSlide?.(b.slideNumber, '')}
                        className="w-full flex items-center justify-between text-xs font-bold text-ink hover:text-brand"
                      >
                        <span>Slide {b.slideNumber}: {b.title}</span>
                        <ArrowRight size={12} />
                      </button>
                      <div className="flex flex-wrap gap-1">
                        {(b.concepts || []).map((c, idx) => (
                          <span
                            key={idx}
                            className="px-2 py-0.5 rounded bg-surface border border-borderSubtle text-[12px] text-inkSecondary"
                          >
                            {c.label}
                          </span>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Rehearsal / Structured Cards / Summary */}
            {result.task !== 'quiz' && result.task !== 'mind_map' && (
              <div className="surface-panel rounded-xl p-5 space-y-3">
                <div className="text-xs text-inkSecondary whitespace-pre-wrap leading-relaxed">
                  {result.summaryMarkdown}
                </div>
                {Array.isArray(result.items) && result.items.length > 0 && (
                  <div className="space-y-2 pt-2 border-t border-borderSubtle">
                    {result.items.map((item, idx) => (
                      <div
                        key={idx}
                        className="p-3 rounded-lg surface-muted border border-borderSubtle text-xs flex items-start justify-between gap-3"
                      >
                        <div className="space-y-1">
                          <span className="font-bold text-ink block">
                            {item.concept || item.prompt || item.slideTitle || `Slide ${item.slideNumber}`}
                          </span>
                          <p className="text-inkSecondary">
                            {item.explanation ||
                              item.keyClaim ||
                              item.talkingPoints ||
                              item.finding ||
                              (item.expectedKeyPoints && item.expectedKeyPoints[0])}
                          </p>
                          {item.speakerNotes && (
                            <p className="text-[12px] text-amber-500 italic">
                              Notes: {item.speakerNotes}
                            </p>
                          )}
                        </div>
                        {item.slideNumber && (
                          <button
                            type="button"
                            onClick={() => onSelectSlide?.(item.slideNumber, item.elementId || '')}
                            className="px-2.5 py-1 rounded-md btn-secondary text-[12px] font-mono font-bold whitespace-nowrap"
                          >
                            Slide {item.slideNumber}
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Right: Source Slide Citations */}
          <div className="lg:col-span-4 surface-panel rounded-xl p-4 space-y-3">
            <span className="text-xs font-bold text-ink block">
              Grounded Slide Citations ({result.citations?.length || 0})
            </span>
            <div className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
              {(result.citations || []).map((cit) => (
                <button
                  key={cit.id}
                  type="button"
                  onClick={() => onSelectSlide?.(cit.slideNumber, cit.elementId || '')}
                  className="w-full text-left p-2.5 rounded-lg surface-muted hover:border-brand/50 border border-borderSubtle text-xs space-y-1 transition-colors"
                >
                  <div className="flex items-center justify-between font-mono text-[12px]">
                    <span className="font-bold text-brand">
                      {cit.citationRef} • Slide {cit.slideNumber}
                    </span>
                    <span className="text-inkMuted">{cit.elementType || 'slide'}</span>
                  </div>
                  <p className="font-semibold text-ink truncate">{cit.slideTitle}</p>
                  <p className="text-[12px] text-inkSecondary line-clamp-3">{cit.passage}</p>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

