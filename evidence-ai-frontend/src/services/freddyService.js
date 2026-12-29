/**
 * Configurable welcome assistant service for Freddy on the EvidenceAI landing page.
 *
 * When `VITE_FREDDY_API_URL` is configured, messages are sent to that backend endpoint.
 * Otherwise, Freddy uses curated, accurate fallback answers grounded strictly in EvidenceAI's
 * documented features (never inventing prices, policies, or unsupported capabilities).
 *
 * No API keys are ever exposed in frontend code.
 */

export const FREDDY_SUGGESTIONS = [
  'What is EvidenceAI?',
  'How does adaptive verification work?',
  'What document formats can I upload?',
  'How are citations traced?',
  'How do I create an account?',
  'Is my data private?',
];

const KNOWLEDGE_BASE = [
  {
    patterns: [/\b(hi|hello|hey|greetings|good morning|good evening|good afternoon)\b/i],
    reply:
      "Hi! I'm Freddy, your EvidenceAI assistant. I can help you understand how EvidenceAI reads your documents, verifies every claim, and traces answers back to exact source passages. What would you like to explore?",
    state: 'happy',
  },
  {
    patterns: [/\bwhat is evidence\s*ai\b|\babout\b|\boverview\b|\bplatform\b/i],
    reply:
      'EvidenceAI is an Evidence-Aware Adaptive RAG platform for document intelligence. Instead of guessing from static top-k chunks, it retrieves passages iteratively, evaluates evidence sufficiency, verifies every factual claim against your sources, and links citations directly to the original document and page.',
    state: 'excited',
  },
  {
    patterns: [/\badaptive\b|\brag\b|\bhow does it work\b|\bverif/i, /\bretriev/i, /\bhybrid\b|\bsearch\b/i],
    reply:
      'When you ask a question, EvidenceAI analyzes query complexity, runs hybrid dense semantic + sparse BM25Okapi retrieval, fuses rankings with Reciprocal Rank Fusion (RRF), and reranks passages. If evidence is insufficient, it expands retrieval depth iteratively (up to 3 rounds). Every claim is labeled Supported, Partially Supported, Conflicting, or Unsupported—and if evidence is missing, it abstains instead of hallucinating.',
    state: 'excited',
  },
  {
    patterns: [/\bformat\b|\bupload\b|\bpdf\b|\bdocx\b|\bpptx\b|\bxlsx\b|\btxt\b|\bfile/i],
    reply:
      'You can upload PDF, DOCX, PPTX, XLSX, and TXT files in your workspace once signed in. EvidenceAI extracts text with page- or slide-level tracking so every answer can point directly back to the exact source location.',
    state: 'happy',
  },
  {
    patterns: [/\bcitation\b|\btrace\b|\bsource\b|\bpage\b|\bproof\b/i],
    reply:
      'Every factual claim in an EvidenceAI answer is paired with numbered inline citations like [1] and [2]. Clicking a citation opens the exact document, page number, and supporting excerpt so you can verify everything yourself in seconds.',
    state: 'happy',
  },
  {
    patterns: [/\bregister\b|\bsign\s*up\b|\bcreate\s*(an\s*)?account\b|\bget\s*started\b|\bjoin\b/i],
    reply:
      'To get started, click the orange "Get Started" button at the top of the page (or in the hero section) to create your account. After verifying your email with a 6-digit code, you can upload documents and begin asking verified questions right away.',
    state: 'happy',
  },
  {
    patterns: [/\blog\s*in\b|\bsign\s*in\b|\bpassword\b|\bforgot\b/i],
    reply:
      'Already have a workspace? Click "Sign In" in the top-right navigation bar. If you forgot your password, you can reset it safely from the Sign In page using the "Forgot password?" link and a 6-digit verification code.',
    state: 'happy',
  },
  {
    patterns: [/\bprivate\b|\bprivacy\b|\bsecurity\b|\bsecure\b|\bsafe\b|\bdata\b/i],
    reply:
      'Your workspace requires authenticated access with hashed credentials and email verification. Your uploaded documents, chats, and verification logs stay scoped to your account inside the EvidenceAI workspace.',
    state: 'curious',
  },
  {
    patterns: [/\banalytics\b|\bexport\b|\breport\b|\bcsv\b|\baudit\b|\bhistory\b/i],
    reply:
      'Inside the app, you get an Analytics dashboard (precision, recall, citation accuracy, and evidence coverage), a searchable Chat History, a Global Search view, an Evidence Verification Center, and an Export Center to generate verifiable PDF, DOCX, and CSV deliverables.',
    state: 'excited',
  },
  {
    patterns: [/\bthank\b|\bthanks\b|\bawesome\b|\bgreat\b|\bcool\b|\bnice\b/i],
    reply:
      "You're welcome! Whenever you're ready to try it on your own documents, just click \"Get Started\" above. Feel free to ask if anything else comes to mind!",
    state: 'happy',
  },
];

const OUT_OF_SCOPE_REPLY = {
  reply:
    "I specialize in EvidenceAI and how its adaptive document intelligence, verification, and citation workflows work. Try asking about uploading documents, how hybrid retrieval works, citations, or how to sign in and get started!",
  state: 'confused',
};

function matchLocalKnowledge(text) {
  const cleaned = text.trim();
  if (!cleaned || cleaned.length < 2) {
    return {
      reply: 'Could you share a bit more about what you would like to know about EvidenceAI?',
      state: 'curious',
    };
  }

  for (const entry of KNOWLEDGE_BASE) {
    if (entry.patterns.some((pattern) => pattern.test(cleaned))) {
      return { reply: entry.reply, state: entry.state };
    }
  }

  return OUT_OF_SCOPE_REPLY;
}

/**
 * Sends a visitor's question to Freddy and returns `{ reply, state, source }`.
 */
export async function askFreddy(question, history = []) {
  const endpoint = import.meta.env.VITE_FREDDY_API_URL;

  if (endpoint) {
    try {
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: question,
          history: history.slice(-6).map((m) => ({ role: m.role, content: m.content })),
        }),
      });
      if (!res.ok) {
        throw new Error(`Assistant service returned ${res.status}`);
      }
      const data = await res.json();
      const reply = data?.reply || data?.answer || data?.message;
      if (reply) {
        return {
          reply,
          state: data?.state || 'happy',
          source: 'api',
        };
      }
    } catch {
      return {
        reply:
          "I couldn't reach the live assistant service right now. Please try again in a moment, or ask me about EvidenceAI features, supported formats, citations, or getting started.",
        state: 'confused',
        source: 'error',
      };
    }
  }

  // Smooth natural thinking delay for the local EvidenceAI welcome guide
  await new Promise((resolve) => setTimeout(resolve, 680));
  const local = matchLocalKnowledge(question);
  return { ...local, source: 'local' };
}

