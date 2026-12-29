import test from 'node:test';
import assert from 'node:assert/strict';
import { documentsByFormat, questionsByDay, statusBreakdown } from '../src/utils/workspaceActivity.js';

const now = new Date(2026, 11, 21, 22, 10); // Monday 22:10 local time
const stamp = (daysAgo) => {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - daysAgo, 14, 30);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
};
const session = (daysAgo, ...answers) => ({
  createdAt: stamp(daysAgo),
  messages: answers.flatMap((evidenceCount) => [
    { sender: 'user' },
    { sender: 'ai', evidenceList: Array(evidenceCount).fill({}) },
  ]),
});

test('questionsByDay counts only real messages from the last seven days', () => {
  const days = questionsByDay([session(0, 2, 0), session(3, 1), session(9, 1)], now);
  assert.equal(days.length, 7);
  assert.deepEqual([days[6].questions, days[6].evidenced], [2, 1]);
  assert.deepEqual([days[3].questions, days[3].evidenced], [1, 1]);
  assert.equal(days.reduce((n, d) => n + d.questions, 0), 3);
});

test('questionsByDay keeps late-evening timestamps on the correct local day and counts per-message dates and uploads', () => {
  const sessions = [
    {
      createdAt: '2026-12-19 13:26',
      createdAtIso: '2026-12-19T13:26:11+05:30',
      messages: [
        { sender: 'user', createdAt: '2026-12-19T14:59:49+05:30' },
        { sender: 'ai', createdAt: '2026-12-19T15:00:44+05:30', evidenceList: [{}] },
        // Follow-up asked on Monday evening inside a Saturday session
        { sender: 'user', createdAt: '2026-12-21T22:05:20+05:30' },
      ],
    },
    {
      // Zone-less late-evening timestamp must NOT shift into Tuesday via UTC coercion
      createdAt: '2026-12-21 22:05',
      messages: [{ sender: 'user' }],
    },
  ];
  const docs = [
    { created_at: '2026-12-19T14:59:25+05:30' },
    { created_at: '2026-12-21T22:00:41+05:30' },
    { created_at: '2026-12-21T22:04:10+05:30' },
  ];

  const days = questionsByDay(sessions, now, docs);
  assert.equal(days[6].day, 'Mon');
  assert.equal(days[4].day, 'Sat');
  assert.deepEqual([days[4].questions, days[4].evidenced, days[4].documents], [1, 1, 1]);
  assert.deepEqual([days[6].questions, days[6].evidenced, days[6].documents], [2, 0, 2]);
});

test('an empty workspace produces zeros, never placeholder values', () => {
  assert.ok(questionsByDay([], now).every((d) => d.questions === 0 && d.evidenced === 0 && d.documents === 0));
  assert.ok(documentsByFormat([]).every((f) => f.count === 0));
  assert.equal(statusBreakdown([]).total, 0);
});

test('documentsByFormat merges legacy and current Office formats', () => {
  const counts = Object.fromEntries(
    documentsByFormat([{ type: 'doc' }, { type: 'docx' }, { type: 'xls' }, { type: 'pdf' }]).map((f) => [f.format, f.count])
  );
  assert.deepEqual([counts.DOCX, counts.XLSX, counts.PDF], [2, 1, 1]);
});

test('statusBreakdown reports counts and shares per canonical status', () => {
  const { total, rows } = statusBreakdown([{ status: 'Supported' }, { status: 'partially_supported' }]);
  assert.equal(total, 2);
  assert.deepEqual(rows.map((r) => r.count), [1, 1, 0, 0]);
});
