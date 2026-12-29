import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const root = path.resolve(import.meta.dirname, '..');

test('Phase 3 frontend intelligence modules exist and export defaults cleanly', () => {
  const required = [
    'src/services/intelligenceService.js',
    'src/components/intelligence/KnowledgeGraphExplorer.jsx',
    'src/components/intelligence/TableEvidenceInspector.jsx',
    'src/components/intelligence/VersionDiffPanel.jsx',
    'src/components/assistant/MultiHopVisualizer.jsx',
  ];
  for (const rel of required) {
    const full = path.join(root, rel);
    assert.ok(fs.existsSync(full), `Missing ${rel}`);
    const content = fs.readFileSync(full, 'utf8');
    assert.ok(content.includes('export '), `No export found in ${rel}`);
  }
});

test('Phase 3 Assistant keeps normal prose clean with collapsed-by-default Multi-Hop and Table panels', () => {
  const assistant = fs.readFileSync(path.join(root, 'src/pages/Assistant.jsx'), 'utf8');
  assert.ok(assistant.includes('MultiHopVisualizer'));
  assert.ok(assistant.includes('TableEvidenceInspector'));
  assert.ok(assistant.includes('expandedHopMsgId'));
  assert.ok(assistant.includes('expandedTableMsgId'));
  assert.ok(assistant.includes('useState(null)'));
  assert.ok(assistant.includes('claim.nliScores'));
  assert.ok(assistant.includes('Self-Reflection Passes'));
});

test('Phase 3 EvidenceCenter and DocumentViewer integrate KG, Table Inspector, and Version Diff', () => {
  const evCenter = fs.readFileSync(path.join(root, 'src/pages/EvidenceCenter.jsx'), 'utf8');
  assert.ok(evCenter.includes('KnowledgeGraphExplorer'));
  assert.ok(evCenter.includes('VersionDiffPanel'));
  assert.ok(evCenter.includes('commonThemes'));

  const viewer = fs.readFileSync(path.join(root, 'src/pages/DocumentViewer.jsx'), 'utf8');
  assert.ok(viewer.includes('TableEvidenceInspector'));
  assert.ok(viewer.includes('KnowledgeGraphExplorer'));
  assert.ok(viewer.includes('getDocumentTables'));
});

