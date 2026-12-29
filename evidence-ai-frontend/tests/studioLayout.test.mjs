import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  STUDIO_LAYOUT_STORAGE_KEY,
  LEFT_PANEL_BOUNDS,
  RIGHT_PANEL_BOUNDS,
  COLLAPSED_RAIL_WIDTH,
  DEFAULT_STUDIO_LAYOUT,
  clampPanelWidth,
  computeResponsivePanelWidths,
  parseStudioLayoutPrefs,
  loadStudioLayoutPrefs,
  saveStudioLayoutPrefs,
} from '../src/utils/studioLayout.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendRoot = path.resolve(__dirname, '..');

test('clampPanelWidth enforces documented min, max, and default fallback', () => {
  assert.equal(clampPanelWidth(120, LEFT_PANEL_BOUNDS), 220);
  assert.equal(clampPanelWidth(220, LEFT_PANEL_BOUNDS), 220);
  assert.equal(clampPanelWidth(410, LEFT_PANEL_BOUNDS), 410);
  assert.equal(clampPanelWidth(800, LEFT_PANEL_BOUNDS), 520);
  assert.equal(clampPanelWidth('not-a-number', LEFT_PANEL_BOUNDS), 320);

  assert.equal(clampPanelWidth(180, RIGHT_PANEL_BOUNDS), 280);
  assert.equal(clampPanelWidth(520, RIGHT_PANEL_BOUNDS), 520);
  assert.equal(clampPanelWidth(900, RIGHT_PANEL_BOUNDS), 520);
  assert.equal(clampPanelWidth(undefined, RIGHT_PANEL_BOUNDS), 360);
});

test('computeResponsivePanelWidths preserves exact defaults on wide desktop and avoids overlap on compact desktop', () => {
  // 1440px / 1920px desktop workspace widths preserve full defaults (320 / 360)
  const wide = computeResponsivePanelWidths({
    containerWidth: 1124,
    leftWidth: 320,
    rightWidth: 360,
    leftCollapsed: false,
    rightCollapsed: false,
  });
  assert.equal(wide.leftRendered, 320);
  assert.equal(wide.rightRendered, 360);
  assert.equal(1124 - wide.leftRendered - wide.rightRendered - 20 >= 280, true);

  // 1280px laptop workspace (~964px): preserves center >= 280px without horizontal overflow
  const laptop = computeResponsivePanelWidths({
    containerWidth: 964,
    leftWidth: 420,
    rightWidth: 440,
    leftCollapsed: false,
    rightCollapsed: false,
  });
  assert.equal(laptop.leftRendered + laptop.rightRendered + 20 <= 964 - 280, true);

  // 1024px tight workspace (~708px): proportionally fits both panels while reserving center chat space
  const tightDesktop = computeResponsivePanelWidths({
    containerWidth: 708,
    leftWidth: 320,
    rightWidth: 360,
    leftCollapsed: false,
    rightCollapsed: false,
  });
  const remainingCenter = 708 - tightDesktop.leftRendered - tightDesktop.rightRendered - 20;
  assert.equal(remainingCenter >= 220, true);
  assert.equal(tightDesktop.leftRendered >= 160, true);
  assert.equal(tightDesktop.rightRendered >= 180, true);
});

test('computeResponsivePanelWidths allocates COLLAPSED_RAIL_WIDTH when panels collapse', () => {
  const collapsed = computeResponsivePanelWidths({
    containerWidth: 1124,
    leftWidth: 380,
    rightWidth: 420,
    leftCollapsed: true,
    rightCollapsed: true,
  });
  assert.equal(collapsed.leftRendered, COLLAPSED_RAIL_WIDTH);
  assert.equal(collapsed.rightRendered, COLLAPSED_RAIL_WIDTH);
});

test('storage helpers safely parse, validate, persist, and strip unexpected fields', () => {
  const store = new Map();
  const mockStorage = {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => store.set(k, String(v)),
  };

  assert.deepEqual(parseStudioLayoutPrefs('{invalid json'), DEFAULT_STUDIO_LAYOUT);

  saveStudioLayoutPrefs(
    {
      leftWidth: 480,
      rightWidth: 120, // clamps to 280
      leftCollapsed: true,
      rightCollapsed: false,
      token: 'should-never-be-saved',
    },
    mockStorage
  );

  const savedRaw = store.get(STUDIO_LAYOUT_STORAGE_KEY);
  assert.ok(savedRaw);
  assert.equal(savedRaw.includes('token'), false);

  const loaded = loadStudioLayoutPrefs(mockStorage);
  assert.deepEqual(loaded, {
    leftWidth: 480,
    rightWidth: 280,
    leftCollapsed: true,
    rightCollapsed: false,
  });
});

test('Assistant page wires ResizeHandle, collapse controls, and responsive mobile drawers', () => {
  const assistantSource = fs.readFileSync(
    path.join(frontendRoot, 'src/pages/Assistant.jsx'),
    'utf8'
  );
  assert.match(assistantSource, /ResizeHandle/);
  assert.match(assistantSource, /resize-handle-left/);
  assert.match(assistantSource, /resize-handle-right/);
  assert.match(assistantSource, /collapse-left-panel/);
  assert.match(assistantSource, /expand-left-panel/);
  assert.match(assistantSource, /collapse-right-panel/);
  assert.match(assistantSource, /expand-right-panel/);
  assert.match(assistantSource, /mobile-evidence-drawer/);
});

