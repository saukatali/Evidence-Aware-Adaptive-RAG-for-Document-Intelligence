import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { mockEvidenceRegistry } from '../src/mock/mockData.js';
import {
  VERIFICATION_STATUSES,
  normalizeStatusFilter,
  countEvidenceByStatus,
  filterEvidenceItems
} from '../src/utils/evidenceStatus.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendRoot = path.resolve(__dirname, '..');

test('US1: VERIFICATION_STATUSES and normalizeStatusFilter handle all four canonical statuses cleanly', () => {
  assert.deepEqual(VERIFICATION_STATUSES, [
    'Supported',
    'Partially Supported',
    'Unsupported',
    'Conflicting'
  ]);

  assert.equal(normalizeStatusFilter(undefined), 'all');
  assert.equal(normalizeStatusFilter(null), 'all');
  assert.equal(normalizeStatusFilter(''), 'all');
  assert.equal(normalizeStatusFilter('ALL'), 'all');

  assert.equal(normalizeStatusFilter('Supported'), 'Supported');
  assert.equal(normalizeStatusFilter('supported'), 'Supported');
  assert.equal(normalizeStatusFilter('Partially Supported'), 'Partially Supported');
  assert.equal(normalizeStatusFilter('partially_supported'), 'Partially Supported');
  assert.equal(normalizeStatusFilter('partially-supported'), 'Partially Supported');
  assert.equal(normalizeStatusFilter('  Unsupported '), 'Unsupported');
  assert.equal(normalizeStatusFilter('CONFLICTING'), 'Conflicting');
  assert.equal(normalizeStatusFilter('unknown_status'), null);
});

test('US1: filterEvidenceItems strictly separates Supported from Partially Supported and Unsupported', () => {
  const sample = [
    { id: '1', status: 'Supported', documentId: 'doc-1', documentName: 'A.pdf', claim: 'Alpha', passage: 'PA' },
    { id: '2', status: 'Partially Supported', documentId: 'doc-1', documentName: 'A.pdf', claim: 'Beta', passage: 'PB' },
    { id: '3', status: 'Unsupported', documentId: 'doc-2', documentName: 'B.pdf', claim: 'Gamma', passage: 'PC' },
    { id: '4', status: 'Conflicting', documentId: 'doc-2', documentName: 'B.pdf', claim: 'Delta', passage: 'PD' }
  ];

  const supportedOnly = filterEvidenceItems(sample, { status: 'Supported' });
  assert.deepEqual(supportedOnly.map((x) => x.id), ['1']);

  const partialOnly = filterEvidenceItems(sample, { status: 'Partially Supported' });
  assert.deepEqual(partialOnly.map((x) => x.id), ['2']);

  const counts = countEvidenceByStatus(sample);
  assert.deepEqual(counts, {
    Supported: 1,
    'Partially Supported': 1,
    Unsupported: 1,
    Conflicting: 1
  });
});

test('US1: EvidenceCenter.jsx uses canonical status filter keys and shared counter helper', () => {
  const src = fs.readFileSync(path.join(frontendRoot, 'src/pages/EvidenceCenter.jsx'), 'utf8');
  assert.doesNotMatch(src, /'partially_supported'/);
  assert.match(src, /VERIFICATION_STATUSES/);
  assert.match(src, /countEvidenceByStatus/);
});

test('US2: Offline mockEvidenceRegistry filters accurately for both canonical labels and snake_case aliases', () => {
  const canonicalPartial = filterEvidenceItems(mockEvidenceRegistry, { status: 'Partially Supported' });
  const snakePartial = filterEvidenceItems(mockEvidenceRegistry, { status: 'partially_supported' });
  assert.equal(canonicalPartial.length, 1);
  assert.deepEqual(canonicalPartial, snakePartial);
  assert.equal(canonicalPartial[0].status, 'Partially Supported');

  const supported = filterEvidenceItems(mockEvidenceRegistry, { status: 'supported' });
  assert.ok(supported.length >= 1);
  assert.ok(supported.every((item) => item.status === 'Supported'));

  const unsupported = filterEvidenceItems(mockEvidenceRegistry, { status: 'unsupported' });
  assert.equal(unsupported.length, 1);
  assert.equal(unsupported[0].status, 'Unsupported');

  const conflicting = filterEvidenceItems(mockEvidenceRegistry, { status: 'conflicting' });
  assert.equal(conflicting.length, 1);
  assert.equal(conflicting[0].status, 'Conflicting');
});

test('US2: evidenceService.js delegates offline mock filtering to filterEvidenceItems', () => {
  const svcSrc = fs.readFileSync(path.join(frontendRoot, 'src/services/evidenceService.js'), 'utf8');
  assert.match(svcSrc, /filterEvidenceItems/);
});

test('US3: filterEvidenceItems composes status + documentId + search and returns empty array for unknown status', () => {
  const combined = filterEvidenceItems(mockEvidenceRegistry, {
    status: 'partially_supported',
    documentId: 'doc-2',
    search: 'hallucinations'
  });
  assert.equal(combined.length, 1);
  assert.equal(combined[0].id, 'ev-3');

  const allItems = filterEvidenceItems(mockEvidenceRegistry, { status: 'all' });
  assert.equal(allItems.length, mockEvidenceRegistry.length);

  const unrecognized = filterEvidenceItems(mockEvidenceRegistry, { status: 'nonexistent_status' });
  assert.deepEqual(unrecognized, []);
});

