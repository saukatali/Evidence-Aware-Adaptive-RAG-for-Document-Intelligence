import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  MESSAGE_TYPES,
  classifyMessageType,
  getMessageUiFlags,
  isPureConversationalSession,
  stripInlineCitations,
  cleanConversationalDisplayText,
} from '../src/utils/chatMessageUi.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendRoot = path.resolve(__dirname, '..');

test('classifyMessageType and getMessageUiFlags hide claims and clutter for casual & general knowledge replies', () => {
  const casualMsg = {
    id: 'm1',
    sender: 'ai',
    text: 'Hello! How can I help you today?',
    messageType: MESSAGE_TYPES.CASUAL,
    showVerification: false,
    claims: [],
    evidenceList: [],
    engineInfo: { provider: 'conversational_router', model: 'gemini-2.5-flash' },
  };
  const casualFlags = getMessageUiFlags(casualMsg);
  assert.equal(casualFlags.messageType, 'casual');
  assert.equal(casualFlags.isCasual, true);
  assert.equal(casualFlags.showClaims, false);
  assert.equal(casualFlags.showCitations, false);
  assert.equal(casualFlags.showTechnicalMetadata, false);

  const gkMsg = {
    id: 'm2',
    sender: 'ai',
    text: 'Hybrid retrieval merges dense vector embeddings with BM25 lexical search.',
    messageType: MESSAGE_TYPES.GENERAL_KNOWLEDGE,
    showVerification: false,
    claims: [],
    evidenceList: [],
  };
  const gkFlags = getMessageUiFlags(gkMsg);
  assert.equal(gkFlags.isGeneralKnowledge, true);
  assert.equal(gkFlags.showClaims, false);
  assert.equal(gkFlags.showCitations, false);
  assert.equal(gkFlags.showTechnicalMetadata, false);
});

test('classifyMessageType handles legacy conversational claim-conv-1 payloads safely', () => {
  const legacyGreeting = {
    id: 'legacy-conv',
    sender: 'ai',
    text: 'Hello! I am **EvidenceAI**...',
    claims: [
      {
        id: 'claim-conv-1',
        text: 'EvidenceAI provides evidence-aware document intelligence and claim-level verification.',
        status: 'Supported',
      },
    ],
    evidenceList: [],
  };
  const flags = getMessageUiFlags(legacyGreeting);
  assert.equal(flags.isCasual, true);
  assert.equal(flags.showClaims, false);
  assert.equal(flags.showTechnicalMetadata, false);
});

test('grounded document_qa and research responses preserve claims, citations, and verification UI', () => {
  const ragMsg = {
    id: 'rag-1',
    sender: 'ai',
    text: 'Hybrid retrieval uses Reciprocal Rank Fusion [1].',
    messageType: MESSAGE_TYPES.RESEARCH,
    showVerification: true,
    claims: [
      {
        id: 'claim-1',
        text: 'Hybrid retrieval uses Reciprocal Rank Fusion.',
        status: 'Supported',
        evidenceId: 'ev-1',
        citationRefs: ['[1]'],
      },
    ],
    evidenceList: [{ id: 'ev-1', citationRef: '[1]', page: 2 }],
  };
  const flags = getMessageUiFlags(ragMsg);
  assert.equal(flags.messageType, 'research');
  assert.equal(flags.isConversationalStyle, false);
  assert.equal(flags.showClaims, true);
  assert.equal(flags.showCitations, true);
  assert.equal(flags.showTechnicalMetadata, true);
});

test('isPureConversationalSession detects greeting-only threads accurately without hiding grounded sessions', () => {
  assert.equal(isPureConversationalSession([]), false);
  assert.equal(
    isPureConversationalSession([
      { id: 'u1', sender: 'user', text: 'Hi' },
      { id: 'a1', sender: 'ai', text: 'Hello! How can I help you today?', messageType: 'casual', claims: [], evidenceList: [] },
    ]),
    true
  );
  assert.equal(
    isPureConversationalSession([
      { id: 'u1', sender: 'user', text: 'Hi' },
      { id: 'a1', sender: 'ai', text: 'Hello! How can I help you today?', messageType: 'casual', claims: [], evidenceList: [] },
      { id: 'u2', sender: 'user', text: 'Summarize this document.' },
      { id: 'a2', sender: 'ai', text: 'Summary [1].', messageType: 'research', claims: [{ id: 'c1' }], evidenceList: [{ id: 'ev1' }] },
    ]),
    false
  );
  assert.equal(classifyMessageType({ sender: 'user', text: 'Hi' }), 'casual');
  assert.equal(classifyMessageType({ sender: 'user', text: 'Summarize slide 2' }), 'user');
});

test('Assistant.jsx renders clean MarkdownMessage and keeps verification details on demand under Sources', () => {
  const src = fs.readFileSync(path.join(frontendRoot, 'src/pages/Assistant.jsx'), 'utf8');
  assert.match(src, /MarkdownMessage/);
  assert.match(src, /showInlineCitations=\{false\}/);
  assert.match(src, /sources-toggle-/);
  assert.match(src, /getMessageUiFlags/);
  assert.match(src, /uiFlags\.showClaims/);
  assert.match(src, /uiFlags\.isConversationalStyle/);
  assert.match(src, /casual-actions-/);
  assert.match(src, /evidence-verification-toggle-/);
  assert.match(src, /evidence-verification-panel-/);
  assert.match(src, /Evidence Verification/);
  assert.match(src, /CONTRADICTED/);
});

test('stripInlineCitations and cleanConversationalDisplayText produce natural ChatGPT-style text without touching code', () => {
  const raw = [
    '### Executive Summary',
    '',
    '(1) Core Thesis/Finding',
    'RDBMS provides strict transactional accuracy [1] [3] .',
    '',
    '(2) Key Verified Takeaways',
    '* **Data Structure:** Organizes records in rows and columns [1, 2].',
    'Array lookup example: `arr[0]` stays intact.',
    '```js',
    'const first = items[0];',
    '```',
  ].join('\n');

  assert.equal(
    stripInlineCitations('RDBMS ensures ACID integrity [3] [5] .'),
    'RDBMS ensures ACID integrity.'
  );
  const cleaned = cleanConversationalDisplayText(raw);
  assert.doesNotMatch(cleaned, /### Executive Summary/);
  assert.doesNotMatch(cleaned, /Core Thesis/);
  assert.doesNotMatch(cleaned, /Key Verified Takeaways/);
  assert.doesNotMatch(cleaned, /\[1\]|\[3\]|\[1, 2\]/);
  assert.match(cleaned, /RDBMS provides strict transactional accuracy\./);
  assert.match(cleaned, /`arr\[0\]`/);
  assert.match(cleaned, /items\[0\]/);
});

