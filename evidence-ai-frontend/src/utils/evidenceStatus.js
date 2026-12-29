export const VERIFICATION_STATUSES = [
  'Supported',
  'Partially Supported',
  'Unsupported',
  'Conflicting'
];

const CANONICAL_STATUS_MAP = {
  supported: 'Supported',
  'partially supported': 'Partially Supported',
  unsupported: 'Unsupported',
  conflicting: 'Conflicting'
};

/**
 * Normalize a status filter value (canonical label, snake_case, hyphenated,
 * or mixed casing) into 'all', a canonical status string, or null if invalid.
 */
export function normalizeStatusFilter(rawStatus) {
  if (rawStatus === undefined || rawStatus === null) {
    return 'all';
  }
  const cleaned = String(rawStatus)
    .trim()
    .toLowerCase()
    .replace(/[\s_-]+/g, ' ')
    .trim();
  if (!cleaned || cleaned === 'all') {
    return 'all';
  }
  return CANONICAL_STATUS_MAP[cleaned] || null;
}

/**
 * Count evidence registry items across the four canonical verification statuses.
 */
export function countEvidenceByStatus(items = []) {
  const counts = {
    Supported: 0,
    'Partially Supported': 0,
    Unsupported: 0,
    Conflicting: 0
  };
  for (const item of items || []) {
    const normalized = normalizeStatusFilter(item?.status);
    if (normalized && normalized !== 'all' && Object.prototype.hasOwnProperty.call(counts, normalized)) {
      counts[normalized] += 1;
    }
  }
  return counts;
}

/**
 * Filter evidence items by normalized status, optional documentId, and search query.
 */
export function filterEvidenceItems(items = [], filters = {}) {
  let results = [...(items || [])];

  const normalizedStatus = normalizeStatusFilter(filters?.status);
  if (normalizedStatus === null) {
    return [];
  }
  if (normalizedStatus !== 'all') {
    results = results.filter(
      (item) => normalizeStatusFilter(item?.status) === normalizedStatus
    );
  }

  if (filters?.documentId && filters.documentId !== 'all') {
    results = results.filter((item) => item?.documentId === filters.documentId);
  }

  if (filters?.search) {
    const q = String(filters.search).toLowerCase();
    results = results.filter(
      (item) =>
        (item?.claim || '').toLowerCase().includes(q) ||
        (item?.passage || '').toLowerCase().includes(q) ||
        (item?.documentName || '').toLowerCase().includes(q)
    );
  }

  return results;
}

