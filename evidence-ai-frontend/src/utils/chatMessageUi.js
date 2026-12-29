export const MESSAGE_TYPES = Object.freeze({
  CASUAL: 'casual',
  GENERAL_KNOWLEDGE: 'general_knowledge',
  DOCUMENT_QA: 'document_qa',
  RESEARCH: 'research',
});

const CASUAL_TEXT_PATTERN =
  /^(?:h+e+l+o+w*|h+i+e*|h+e+y+a*|hola|howdy|sup|yo|good\s+(?:morning|afternoon|evening|night)|how\s+(?:are\s+you|r\s+u)|thanks?(?:\s+you)?|thx|ty|bye|goodbye|ok|okay|cool|great|awesome|got\s+it|sounds\s+good)\b[!?.~\s]*$/i;

const CASUAL_AI_REPLY_PREFIXES = [
  'hello! how can i help you today?',
  "i'm doing great",
  "you're welcome!",
  'goodbye!',
  'sounds good!',
  'good morning!',
  'good afternoon!',
  'good evening!',
  'good night!',
  "i'm **evidenceai**",
  'hello! i am **evidenceai**',
];

/**
 * Resolve canonical message display category ('user' | 'casual' | 'general_knowledge' | 'document_qa' | 'research')
 * using backend metadata first, with safe structural fallbacks for legacy messages.
 */
export function classifyMessageType(msg) {
  if (!msg || msg.sender !== 'ai') {
    const rawUser = String(msg?.text || '').trim();
    if (CASUAL_TEXT_PATTERN.test(rawUser)) {
      return MESSAGE_TYPES.CASUAL;
    }
    return 'user';
  }

  const explicit = msg.messageType;
  if (
    explicit === MESSAGE_TYPES.CASUAL ||
    explicit === MESSAGE_TYPES.GENERAL_KNOWLEDGE ||
    explicit === MESSAGE_TYPES.DOCUMENT_QA ||
    explicit === MESSAGE_TYPES.RESEARCH
  ) {
    return explicit;
  }

  const strategy = msg.retrievalDiagnostics?.strategy;
  const provider = msg.engineInfo?.provider;
  if (
    strategy === 'conversational' ||
    provider === 'conversational_router' ||
    (Array.isArray(msg.claims) && msg.claims.length === 1 && msg.claims[0]?.id === 'claim-conv-1')
  ) {
    return MESSAGE_TYPES.CASUAL;
  }

  if (
    strategy === 'general_knowledge' ||
    provider === 'general_knowledge_fallback' ||
    provider === 'gemini_general'
  ) {
    return MESSAGE_TYPES.GENERAL_KNOWLEDGE;
  }

  const claims = Array.isArray(msg.claims) ? msg.claims : [];
  const evidenceList = Array.isArray(msg.evidenceList) ? msg.evidenceList : [];
  if (claims.length === 0 && evidenceList.length === 0) {
    const low = String(msg.text || '').trim().toLowerCase();
    if (
      low &&
      !/abstain|could not locate|no document evidence|insufficient/i.test(low) &&
      CASUAL_AI_REPLY_PREFIXES.some((prefix) => low.startsWith(prefix))
    ) {
      return MESSAGE_TYPES.CASUAL;
    }
  }

  return MESSAGE_TYPES.DOCUMENT_QA;
}

/**
 * Determine conditional UI sections for a chat message.
 */
export function getMessageUiFlags(msg) {
  const messageType = classifyMessageType(msg);
  const isUser = msg?.sender !== 'ai';
  const isCasual = messageType === MESSAGE_TYPES.CASUAL;
  const isGeneralKnowledge = messageType === MESSAGE_TYPES.GENERAL_KNOWLEDGE;
  const isConversationalStyle = isCasual || isGeneralKnowledge;

  const claims = Array.isArray(msg?.claims) ? msg.claims : [];
  const evidenceList = Array.isArray(msg?.evidenceList) ? msg.evidenceList : [];

  return {
    messageType,
    isUser,
    isCasual,
    isGeneralKnowledge,
    isConversationalStyle,
    showClaims:
      !isUser &&
      !isConversationalStyle &&
      msg?.showVerification !== false &&
      claims.length > 0,
    showCitations: !isUser && !isConversationalStyle,
    showTechnicalMetadata: !isConversationalStyle,
    hasEvidence: !isUser && !isConversationalStyle && evidenceList.length > 0,
  };
}

/**
 * True when an active session contains only casual or general-knowledge exchanges with zero grounded evidence.
 */
export function isPureConversationalSession(messages) {
  if (!Array.isArray(messages) || messages.length === 0) {
    return false;
  }
  const aiMessages = messages.filter((m) => m?.sender === 'ai');
  if (aiMessages.length === 0) {
    return false;
  }
  return aiMessages.every((m) => {
    const flags = getMessageUiFlags(m);
    const hasCitations = Array.isArray(m.evidenceList) && m.evidenceList.length > 0;
    const hasClaims = !flags.isConversationalStyle && Array.isArray(m.claims) && m.claims.length > 0;
    return flags.isConversationalStyle && !hasCitations && !hasClaims;
  });
}

const INLINE_CITATION_RE =
  /[ \t]*\[\s*\d+(?:\s*[,;\-–]\s*\d+)*\s*\](?:\s*\[\s*\d+(?:\s*[,;\-–]\s*\d+)*\s*\])*/g;

const FORMAL_HEADING_NOISE_RE =
  /^(?:#{1,6}\s*|\*\*\s*)?(?:\(\d+\)\s*)?(?:executive\s+summary|core\s+thesis(?:\s*\/\s*findings?)?|key\s+verified\s+takeaways?|operational\s+implications?|evidence\s+supported|source\s+verification|verified\s+output)(?:\s*\*\*)?[:\s—–-]*$/i;

/**
 * Strip inline numeric citation markers like [1], [2], [1, 3] from conversational prose
 * outside fenced code blocks so legacy saved messages read naturally too.
 */
export function stripInlineCitations(text) {
  if (!text) return '';
  return String(text)
    .split(/(```[\s\S]*?```|`[^`\n]+`)/g)
    .map((segment) => {
      if ((segment.startsWith('```') && segment.endsWith('```')) || (segment.startsWith('`') && segment.endsWith('`'))) {
        return segment;
      }
      return segment
        .replace(INLINE_CITATION_RE, '')
        .replace(/[ \t]*\(\s*\)/g, '')
        .replace(/[ \t]+([.,;:!?])/g, '$1')
        .split('\n')
        .map((line) => line.replace(/(?<=\S)[ \t]{2,}/g, ' ').trimEnd())
        .join('\n');
    })
    .join('')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

/**
 * Remove boilerplate academic section headings from normal conversational answers
 * (e.g. legacy saved messages produced before prompt cleanup).
 */
export function cleanConversationalDisplayText(text, { stripHeadings = true } = {}) {
  const withoutCits = stripInlineCitations(text);
  if (!stripHeadings) return withoutCits;
  return withoutCits
    .split('\n')
    .filter((line) => {
      const trimmed = line.trim();
      return !(trimmed && FORMAL_HEADING_NOISE_RE.test(trimmed));
    })
    .join('\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

