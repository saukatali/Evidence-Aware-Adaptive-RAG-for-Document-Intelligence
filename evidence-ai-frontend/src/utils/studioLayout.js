export const STUDIO_LAYOUT_STORAGE_KEY = 'evidenceai_research_studio_layout_v1';

export const LEFT_PANEL_BOUNDS = Object.freeze({
  min: 220,
  default: 320,
  max: 520,
});

export const RIGHT_PANEL_BOUNDS = Object.freeze({
  min: 280,
  default: 360,
  max: 520,
});

export const COLLAPSED_RAIL_WIDTH = 44;
export const RESIZE_HANDLE_WIDTH = 10;
export const MIN_CENTER_WIDTH = 280;
export const DESKTOP_WORKSPACE_BREAKPOINT = 1024;

export const DEFAULT_STUDIO_LAYOUT = Object.freeze({
  leftWidth: LEFT_PANEL_BOUNDS.default,
  rightWidth: RIGHT_PANEL_BOUNDS.default,
  leftCollapsed: false,
  rightCollapsed: false,
});

/**
 * Clamp a numeric width into [bounds.min, Math.min(bounds.max, maxAvailable)].
 */
export function clampPanelWidth(value, bounds, maxAvailable = bounds.max) {
  const num = Number(value);
  if (!Number.isFinite(num)) {
    return bounds.default;
  }
  const effectiveMax = Number.isFinite(maxAvailable)
    ? Math.max(bounds.min, Math.min(bounds.max, Math.floor(maxAvailable)))
    : bounds.max;
  return Math.max(bounds.min, Math.min(effectiveMax, Math.round(num)));
}

/**
 * Compute non-overlapping rendered panel widths inside the measured desktop container.
 * Preserves stored user preferences when room permits and shrinks proportionally on narrow laptops.
 */
export function computeResponsivePanelWidths({
  containerWidth,
  leftWidth,
  rightWidth,
  leftCollapsed,
  rightCollapsed,
}) {
  const safeLeftPref = clampPanelWidth(leftWidth, LEFT_PANEL_BOUNDS);
  const safeRightPref = clampPanelWidth(rightWidth, RIGHT_PANEL_BOUNDS);

  const leftActive = !leftCollapsed;
  const rightActive = !rightCollapsed;

  // Before ResizeObserver reports a width, return validated preferences directly.
  if (!Number.isFinite(containerWidth) || containerWidth <= 0) {
    return {
      leftRendered: leftActive ? safeLeftPref : COLLAPSED_RAIL_WIDTH,
      rightRendered: rightActive ? safeRightPref : COLLAPSED_RAIL_WIDTH,
      leftMaxAllowed: LEFT_PANEL_BOUNDS.max,
      rightMaxAllowed: RIGHT_PANEL_BOUNDS.max,
    };
  }

  const fixedRailSpace =
    (leftCollapsed ? COLLAPSED_RAIL_WIDTH : 0) +
    (rightCollapsed ? COLLAPSED_RAIL_WIDTH : 0) +
    (leftActive ? RESIZE_HANDLE_WIDTH : 0) +
    (rightActive ? RESIZE_HANDLE_WIDTH : 0);

  const effectiveCenterMin = Math.min(
    MIN_CENTER_WIDTH,
    Math.max(220, Math.floor(containerWidth * 0.34))
  );
  const maxCombinedPanels = Math.max(0, Math.floor(containerWidth - fixedRailSpace - effectiveCenterMin));

  if (leftActive && rightActive) {
    const requestedTotal = safeLeftPref + safeRightPref;
    let leftRendered = safeLeftPref;
    let rightRendered = safeRightPref;

    if (requestedTotal > maxCombinedPanels) {
      const minTotal = LEFT_PANEL_BOUNDS.min + RIGHT_PANEL_BOUNDS.min;
      if (maxCombinedPanels >= minTotal) {
        // Trim excess proportionally while respecting panel minimums first.
        const excess = requestedTotal - maxCombinedPanels;
        const leftFlex = safeLeftPref - LEFT_PANEL_BOUNDS.min;
        const rightFlex = safeRightPref - RIGHT_PANEL_BOUNDS.min;
        const totalFlex = leftFlex + rightFlex;
        if (totalFlex > 0) {
          const leftTrim = Math.round((excess * leftFlex) / totalFlex);
          const rightTrim = excess - leftTrim;
          leftRendered = Math.max(LEFT_PANEL_BOUNDS.min, safeLeftPref - leftTrim);
          rightRendered = Math.max(RIGHT_PANEL_BOUNDS.min, safeRightPref - rightTrim);
        }
      } else {
        // Tight 1024px viewport with expanded navigation sidebar: scale proportionally so nothing overlaps.
        const ratio = maxCombinedPanels / minTotal;
        leftRendered = Math.max(160, Math.floor(LEFT_PANEL_BOUNDS.min * ratio));
        rightRendered = Math.max(180, maxCombinedPanels - leftRendered);
      }
    }

    return {
      leftRendered,
      rightRendered,
      leftMaxAllowed: Math.max(
        LEFT_PANEL_BOUNDS.min,
        Math.min(LEFT_PANEL_BOUNDS.max, maxCombinedPanels - rightRendered)
      ),
      rightMaxAllowed: Math.max(
        RIGHT_PANEL_BOUNDS.min,
        Math.min(RIGHT_PANEL_BOUNDS.max, maxCombinedPanels - leftRendered)
      ),
    };
  }

  if (leftActive) {
    const maxLeft = Math.min(LEFT_PANEL_BOUNDS.max, Math.max(LEFT_PANEL_BOUNDS.min, maxCombinedPanels));
    return {
      leftRendered: Math.min(safeLeftPref, maxLeft),
      rightRendered: COLLAPSED_RAIL_WIDTH,
      leftMaxAllowed: maxLeft,
      rightMaxAllowed: RIGHT_PANEL_BOUNDS.max,
    };
  }

  if (rightActive) {
    const maxRight = Math.min(RIGHT_PANEL_BOUNDS.max, Math.max(RIGHT_PANEL_BOUNDS.min, maxCombinedPanels));
    return {
      leftRendered: COLLAPSED_RAIL_WIDTH,
      rightRendered: Math.min(safeRightPref, maxRight),
      leftMaxAllowed: LEFT_PANEL_BOUNDS.max,
      rightMaxAllowed: maxRight,
    };
  }

  return {
    leftRendered: COLLAPSED_RAIL_WIDTH,
    rightRendered: COLLAPSED_RAIL_WIDTH,
    leftMaxAllowed: LEFT_PANEL_BOUNDS.max,
    rightMaxAllowed: RIGHT_PANEL_BOUNDS.max,
  };
}

/**
 * Safely parse persisted panel dimensions and collapse booleans from storage.
 */
export function parseStudioLayoutPrefs(rawValue) {
  if (!rawValue) {
    return { ...DEFAULT_STUDIO_LAYOUT };
  }
  try {
    const parsed = typeof rawValue === 'string' ? JSON.parse(rawValue) : rawValue;
    if (!parsed || typeof parsed !== 'object') {
      return { ...DEFAULT_STUDIO_LAYOUT };
    }
    return {
      leftWidth: clampPanelWidth(parsed.leftWidth, LEFT_PANEL_BOUNDS),
      rightWidth: clampPanelWidth(parsed.rightWidth, RIGHT_PANEL_BOUNDS),
      leftCollapsed: Boolean(parsed.leftCollapsed),
      rightCollapsed: Boolean(parsed.rightCollapsed),
    };
  } catch {
    return { ...DEFAULT_STUDIO_LAYOUT };
  }
}

export function loadStudioLayoutPrefs(storage = typeof window !== 'undefined' ? window.localStorage : null) {
  if (!storage) return { ...DEFAULT_STUDIO_LAYOUT };
  try {
    return parseStudioLayoutPrefs(storage.getItem(STUDIO_LAYOUT_STORAGE_KEY));
  } catch {
    return { ...DEFAULT_STUDIO_LAYOUT };
  }
}

export function saveStudioLayoutPrefs(
  prefs,
  storage = typeof window !== 'undefined' ? window.localStorage : null
) {
  if (!storage || !prefs) return;
  try {
    const sanitized = {
      leftWidth: clampPanelWidth(prefs.leftWidth, LEFT_PANEL_BOUNDS),
      rightWidth: clampPanelWidth(prefs.rightWidth, RIGHT_PANEL_BOUNDS),
      leftCollapsed: Boolean(prefs.leftCollapsed),
      rightCollapsed: Boolean(prefs.rightCollapsed),
    };
    storage.setItem(STUDIO_LAYOUT_STORAGE_KEY, JSON.stringify(sanitized));
  } catch {
    // Ignore storage quota or private-mode errors safely.
  }
}

