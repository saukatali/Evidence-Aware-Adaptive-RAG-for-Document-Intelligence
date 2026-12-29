import { useState } from 'react';
import { motion, AnimatePresence } from 'motion/react';
import {
  Brain,
  Search,
  Sparkles,
  GitMerge,
  ArrowUpDown,
  ShieldCheck,
  FileCheck,
  FileText,
  X,
  ChevronRight,
} from 'lucide-react';
import { mockAdaptiveRetrievalSteps } from '../../mock/mockData';

const ICONS = [
  Brain,
  Sparkles,
  Search,
  FileText,
  GitMerge,
  ArrowUpDown,
  ShieldCheck,
  FileCheck,
];

export default function AdaptivePipelineModal({ isOpen, onClose }) {
  const [activeStep, setActiveStep] = useState(0);

  const current = mockAdaptiveRetrievalSteps[activeStep];
  const CurrentIcon = ICONS[activeStep] || Brain;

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
            className="surface-elevated rounded-2xl max-w-3xl w-full overflow-hidden flex flex-col max-h-[90vh]"
          >
            <div className="px-6 py-4 border-b border-borderSubtle flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="w-8 h-8 rounded-lg bg-brand/15 border border-brand/25 text-brand flex items-center justify-center font-mono font-bold text-xs">
                  8x
                </div>
                <div>
                  <h3 className="card-title">
                    Evidence-Aware Adaptive Retrieval Pipeline
                  </h3>
                  <p className="text-xs sm:text-sm text-inkMuted mt-0.5">
                    Multi-query hybrid retrieval, deduplication, and claim verification architecture
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label="Close pipeline modal"
                className="p-1.5 rounded-lg text-inkMuted hover:text-ink hover:bg-mutedSurface transition-colors"
              >
                <X size={18} />
              </button>
            </div>

            <div className="p-4 surface-muted border-b border-borderSubtle overflow-x-auto">
              <div className="flex items-center gap-2 min-w-[550px]">
                {mockAdaptiveRetrievalSteps.map((s, idx) => {
                  const StepIcon = ICONS[idx] || Brain;
                  const isSelected = activeStep === idx;
                  return (
                    <button
                      key={s.step}
                      type="button"
                      onClick={() => setActiveStep(idx)}
                      className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                        isSelected ? 'btn-primary' : 'btn-secondary'
                      }`}
                    >
                      <StepIcon size={13} />
                      <span>
                        {s.step}. {s.name}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="p-6 overflow-y-auto space-y-5">
              <div className="flex items-start gap-4 p-4 rounded-xl bg-brand/10 border border-brand/25">
                <div className="w-11 h-11 rounded-xl bg-brandSolid text-white flex items-center justify-center flex-shrink-0">
                  <CurrentIcon size={22} />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-brand">
                      Stage {current.step} of 8
                    </span>
                    <span className="text-inkMuted">•</span>
                    <h4 className="text-base font-bold text-ink">{current.name}</h4>
                  </div>
                  <p className="text-xs sm:text-sm text-inkSecondary mt-1 leading-relaxed">
                    {current.description}
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="p-4 rounded-xl surface-muted">
                  <span className="text-[12px] font-semibold text-brand block mb-2">
                    Subsystem Implementation
                  </span>
                  <p className="text-sm text-inkSecondary leading-relaxed">
                    {activeStep === 0 &&
                      'Classifies intent (factual, comparative, summary, numerical) and recommends initial adaptive depth k.'}
                    {activeStep === 1 &&
                      'Removes filler phrasing via deterministic query rewriting and decomposes compound comparisons into sub-queries.'}
                    {activeStep === 2 &&
                      'Executes cosine similarity search across indexed semantic embeddings with private workspace and document scoping.'}
                    {activeStep === 3 &&
                      'Executes BM25 lexical scoring for exact entities, identifiers, and verbatim terms.'}
                    {activeStep === 4 &&
                      'Merges semantic and lexical rankings via Reciprocal Rank Fusion and removes near-duplicate passages.'}
                    {activeStep === 5 &&
                      'Computes calibrated coverage and phrase overlap scores and attaches neighboring passage context.'}
                    {activeStep === 6 &&
                      'Verifies claims with polarity and numeric consistency rules into Supported, Partially Supported, Unsupported, or Conflicting.'}
                    {activeStep === 7 &&
                      'Generates citation-bound responses in Q&A, Executive Summary, Technical, Compare, Table, or Outline modes.'}
                  </p>
                </div>

                <div className="p-4 rounded-xl surface-muted">
                  <span className="text-[12px] font-semibold text-inkSecondary block mb-2">
                    Integrity & Abstention Guard
                  </span>
                  <p className="text-sm text-inkSecondary leading-relaxed">
                    {activeStep === 6 || activeStep === 7
                      ? 'Automatically triggers honest abstention when retrieval sufficiency falls below threshold rather than inventing unverified text.'
                      : 'Every indexed passage preserves page number or spreadsheet sheet coordinates so citations resolve straight to the original source.'}
                  </p>
                </div>
              </div>
            </div>

            <div className="px-6 py-3.5 border-t border-borderSubtle surface-muted flex items-center justify-between">
              <button
                type="button"
                onClick={() => setActiveStep((prev) => Math.max(0, prev - 1))}
                disabled={activeStep === 0}
                className="px-3.5 py-2 rounded-lg btn-secondary text-sm font-semibold disabled:opacity-40"
              >
                Previous Stage
              </button>

              <span className="text-xs font-mono text-inkMuted">
                {activeStep + 1} / {mockAdaptiveRetrievalSteps.length}
              </span>

              <button
                type="button"
                onClick={() =>
                  setActiveStep((prev) =>
                    Math.min(mockAdaptiveRetrievalSteps.length - 1, prev + 1)
                  )
                }
                disabled={activeStep === mockAdaptiveRetrievalSteps.length - 1}
                className="px-3.5 py-2 rounded-lg btn-primary text-sm font-semibold disabled:opacity-40 flex items-center gap-1"
              >
                <span>Next Stage</span>
                <ChevronRight size={13} />
              </button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
