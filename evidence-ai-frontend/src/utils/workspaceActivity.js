import { VERIFICATION_STATUSES, countEvidenceByStatus } from './evidenceStatus.js';

/**
 * Chart data counted from the workspace's own records (sessions, documents, evidence), so every bar
 * stands for something that happened.
 */

const DAY_MS = 24 * 60 * 60 * 1000;

/**
 * Parse API timestamps safely without shifting timezone-naive local values into the wrong day.
 * - Strings with an explicit zone (`Z` or `±HH:MM`) are parsed at their exact instant.
 * - Legacy zone-less strings (`"2026-12-21 22:05"`) are parsed in local time so late-evening
 *   IST/local events stay on the day they actually happened.
 */
function parseApiDate(value) {
  if (!value) return null;
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value;
  const text = String(value).trim();
  if (!text) return null;
  const isoLike = text.includes(' ') && /^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}/.test(text)
    ? text.replace(/\s+/, 'T')
    : text;
  const date = new Date(isoLike);
  return Number.isNaN(date.getTime()) ? null : date;
}

const startOfDay = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();

/**
 * Daily workspace activity for the last seven days:
 * - questions asked (dated by each message's `createdAt`, falling back to session date)
 * - AI answers that returned cited evidence
 * - documents uploaded (dated by `created_at` / `createdAt` / `uploadedDate`)
 */
export function questionsByDay(sessions = [], now = new Date(), documents = []) {
  const today = startOfDay(now);
  const days = Array.from({ length: 7 }, (_, i) => {
    const date = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 6 + i);
    return {
      day: date.toLocaleDateString('en-US', { weekday: 'short' }),
      date: date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
      questions: 0,
      evidenced: 0,
      documents: 0,
    };
  });

  const bucketFor = (rawDate) => {
    const parsed = parseApiDate(rawDate);
    if (!parsed) return null;
    const age = Math.round((today - startOfDay(parsed)) / DAY_MS);
    return age >= 0 && age < 7 ? days[6 - age] : null;
  };

  for (const session of sessions) {
    const sessionFallback = session?.createdAtIso || session?.createdAt;
    for (const message of session?.messages || []) {
      const bucket = bucketFor(message?.createdAt || sessionFallback);
      if (!bucket) continue;
      if (message.sender === 'user') bucket.questions += 1;
      else if (message.evidenceList?.length > 0) bucket.evidenced += 1;
    }
  }

  for (const doc of documents) {
    const bucket = bucketFor(doc?.created_at || doc?.createdAt || doc?.uploadedDate);
    if (bucket) bucket.documents += 1;
  }

  return days;
}

const FORMAT_LABELS = { doc: 'DOCX', docx: 'DOCX', ppt: 'PPTX', pptx: 'PPTX', xls: 'XLSX', xlsx: 'XLSX' };

export function documentsByFormat(documents = []) {
  const counts = { PDF: 0, DOCX: 0, PPTX: 0, XLSX: 0, TXT: 0 };
  for (const doc of documents) {
    const type = String(doc?.type || '').toLowerCase();
    if (!type) continue;
    const label = FORMAT_LABELS[type] || type.toUpperCase();
    counts[label] = (counts[label] || 0) + 1;
  }
  return Object.entries(counts).map(([format, count]) => ({ format, count }));
}

export function statusBreakdown(evidence = []) {
  const counts = countEvidenceByStatus(evidence);
  const total = VERIFICATION_STATUSES.reduce((sum, status) => sum + counts[status], 0);
  return {
    total,
    rows: VERIFICATION_STATUSES.map((status) => ({
      status,
      count: counts[status],
      share: total ? Math.round((counts[status] / total) * 100) : 0,
    })),
  };
}
