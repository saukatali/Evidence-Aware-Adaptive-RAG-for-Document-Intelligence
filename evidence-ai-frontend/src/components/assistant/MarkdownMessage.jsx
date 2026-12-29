import { Fragment } from 'react';
import { cleanConversationalDisplayText } from '../../utils/chatMessageUi';

function renderInline(segment, keyPrefix, onCitationClick, citationState) {
  const pattern = onCitationClick
    ? /(\[\d+\]|\*\*[^*\n]+\*\*|`[^`\n]+`|\*[^*\n]+\*)/g
    : /(\*\*[^*\n]+\*\*|`[^`\n]+`|\*[^*\n]+\*)/g;

  return String(segment)
    .split(pattern)
    .map((part, idx) => {
      if (!part) return null;

      if (onCitationClick && /^\[\d+\]$/.test(part)) {
        const isMapped = citationState?.mappedRefs?.has(part);
        const isSelected = citationState?.selectedRef === part;
        return (
          <button
            key={`${keyPrefix}-cit-${idx}`}
            type="button"
            onClick={() => onCitationClick(part)}
            title={isMapped ? `Inspect source for ${part}` : `Source ${part} unavailable`}
            className={`inline-flex items-center px-1.5 py-0.5 mx-0.5 rounded font-mono text-[12px] font-semibold border transition-colors align-baseline ${
              isSelected
                ? 'btn-primary'
                : isMapped
                  ? 'bg-brand/12 text-brand border-brand/30 hover:bg-brand/20'
                  : 'surface-muted text-inkMuted border-borderSubtle'
            }`}
          >
            {part}
          </button>
        );
      }

      if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
        return (
          <strong key={`${keyPrefix}-b-${idx}`} className="font-semibold text-ink">
            {part.slice(2, -2)}
          </strong>
        );
      }

      if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
        return (
          <code
            key={`${keyPrefix}-c-${idx}`}
            className="font-mono text-[13px] px-1.5 py-0.5 rounded bg-surface border border-borderSubtle text-ink"
          >
            {part.slice(1, -1)}
          </code>
        );
      }

      if (part.startsWith('*') && part.endsWith('*') && part.length > 2 && !part.startsWith('* ')) {
        return (
          <em key={`${keyPrefix}-i-${idx}`} className="italic">
            {part.slice(1, -1)}
          </em>
        );
      }

      return <Fragment key={`${keyPrefix}-t-${idx}`}>{part}</Fragment>;
    });
}

function parseTableCells(line) {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '');
  return trimmed.split('|').map((cell) => cell.trim());
}

/**
 * Lightweight, safe, dependency-free Markdown renderer designed for clean ChatGPT-style readability.
 * Supports headings, paragraphs, bold/italic, inline code, fenced code blocks,
 * bullet lists, numbered lists, blockquotes, and tables.
 */
export default function MarkdownMessage({
  text,
  messageType = 'document_qa',
  showInlineCitations = false,
  onCitationClick,
  citationState,
  keyPrefix = 'md',
}) {
  const isFormalMode = messageType === 'research';
  const preparedText = showInlineCitations
    ? String(text || '')
    : cleanConversationalDisplayText(text, { stripHeadings: !isFormalMode });

  if (!preparedText) return null;

  const codeSplits = preparedText.split(/(```[\s\S]*?```)/g);
  const elements = [];

  codeSplits.forEach((chunk, chunkIdx) => {
    if (!chunk) return;
    if (chunk.startsWith('```') && chunk.endsWith('```')) {
      const inner = chunk.slice(3, -3).replace(/^[a-zA-Z0-9_-]*\n/, '');
      elements.push(
        <pre
          key={`${keyPrefix}-pre-${chunkIdx}`}
          className="p-3.5 rounded-lg surface-panel border border-borderSubtle overflow-x-auto font-mono text-[13px] leading-relaxed text-ink"
        >
          <code>{inner}</code>
        </pre>
      );
      return;
    }

    const lines = chunk.replace(/\r\n/g, '\n').split('\n');
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];
      const trimmed = line.trim();

      if (!trimmed) {
        i += 1;
        continue;
      }

      // Markdown Table
      if (
        trimmed.startsWith('|') &&
        i + 1 < lines.length &&
        /^\|?[\s\-:|]+\|[\s\-:|]*$/.test(lines[i + 1].trim())
      ) {
        const headerCells = parseTableCells(lines[i]);
        i += 2;
        const bodyRows = [];
        while (i < lines.length && lines[i].trim().startsWith('|')) {
          bodyRows.push(parseTableCells(lines[i]));
          i += 1;
        }
        elements.push(
          <div
            key={`${keyPrefix}-tbl-${chunkIdx}-${i}`}
            className="overflow-x-auto rounded-lg border border-borderSubtle"
          >
            <table className="w-full text-left text-[13px] border-collapse">
              <thead>
                <tr className="surface-panel border-b border-borderSubtle">
                  {headerCells.map((hc, hIdx) => (
                    <th key={hIdx} className="px-3 py-2 font-semibold text-ink">
                      {renderInline(
                        hc,
                        `${keyPrefix}-th-${chunkIdx}-${i}-${hIdx}`,
                        showInlineCitations ? onCitationClick : null,
                        citationState
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-borderSubtle">
                {bodyRows.map((row, rIdx) => (
                  <tr key={rIdx} className="hover:bg-mutedSurface/40">
                    {row.map((cell, cIdx) => (
                      <td key={cIdx} className="px-3 py-2 text-inkSecondary align-top">
                        {renderInline(
                          cell,
                          `${keyPrefix}-td-${chunkIdx}-${i}-${rIdx}-${cIdx}`,
                          showInlineCitations ? onCitationClick : null,
                          citationState
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
        continue;
      }

      // Markdown Headings (# .. ####)
      const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
      if (headingMatch) {
        const level = headingMatch[1].length;
        const content = headingMatch[2].trim();
        const cls =
          level <= 2
            ? 'text-[16px] font-semibold text-ink pt-1.5 leading-snug'
            : 'text-[14.5px] font-semibold text-ink pt-1 leading-snug';
        elements.push(
          <h4 key={`${keyPrefix}-h-${chunkIdx}-${i}`} className={cls}>
            {renderInline(
              content,
              `${keyPrefix}-hi-${chunkIdx}-${i}`,
              showInlineCitations ? onCitationClick : null,
              citationState
            )}
          </h4>
        );
        i += 1;
        continue;
      }

      // Horizontal rule
      if (/^(?:---|\*\*\*|___)$/.test(trimmed)) {
        elements.push(
          <hr key={`${keyPrefix}-hr-${chunkIdx}-${i}`} className="border-borderSubtle my-1" />
        );
        i += 1;
        continue;
      }

      // Blockquote
      if (trimmed.startsWith('> ')) {
        const quoteLines = [];
        while (i < lines.length && lines[i].trim().startsWith('> ')) {
          quoteLines.push(lines[i].trim().slice(2));
          i += 1;
        }
        elements.push(
          <blockquote
            key={`${keyPrefix}-bq-${chunkIdx}-${i}`}
            className="border-l-2 border-brand/50 pl-3.5 py-0.5 text-inkMuted italic"
          >
            {renderInline(
              quoteLines.join(' '),
              `${keyPrefix}-bqi-${chunkIdx}-${i}`,
              showInlineCitations ? onCitationClick : null,
              citationState
            )}
          </blockquote>
        );
        continue;
      }

      // Unordered Bullet List (- , * , • )
      if (/^(?:[-*•])\s+/.test(trimmed)) {
        const items = [];
        while (i < lines.length && /^(?:[-*•])\s+/.test(lines[i].trim())) {
          items.push(lines[i].trim().replace(/^(?:[-*•])\s+/, ''));
          i += 1;
        }
        elements.push(
          <ul
            key={`${keyPrefix}-ul-${chunkIdx}-${i}`}
            className="list-disc pl-5 space-y-1.5 marker:text-inkMuted"
          >
            {items.map((item, idx) => (
              <li key={idx} className="leading-[1.68] pl-0.5">
                {renderInline(
                  item,
                  `${keyPrefix}-uli-${chunkIdx}-${i}-${idx}`,
                  showInlineCitations ? onCitationClick : null,
                  citationState
                )}
              </li>
            ))}
          </ul>
        );
        continue;
      }

      // Ordered Numbered List (1. , 2. )
      if (/^\d+\.\s+/.test(trimmed)) {
        const items = [];
        while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
          items.push(lines[i].trim().replace(/^\d+\.\s+/, ''));
          i += 1;
        }
        elements.push(
          <ol
            key={`${keyPrefix}-ol-${chunkIdx}-${i}`}
            className="list-decimal pl-5 space-y-1.5 marker:text-inkMuted"
          >
            {items.map((item, idx) => (
              <li key={idx} className="leading-[1.68] pl-0.5">
                {renderInline(
                  item,
                  `${keyPrefix}-oli-${chunkIdx}-${i}-${idx}`,
                  showInlineCitations ? onCitationClick : null,
                  citationState
                )}
              </li>
            ))}
          </ol>
        );
        continue;
      }

      // Paragraph — collect consecutive plain lines
      const paraLines = [];
      while (i < lines.length) {
        const cur = lines[i].trim();
        if (
          !cur ||
          /^#{1,4}\s+/.test(cur) ||
          /^(?:[-*•])\s+/.test(cur) ||
          /^\d+\.\s+/.test(cur) ||
          cur.startsWith('> ') ||
          cur.startsWith('|') ||
          /^(?:---|\*\*\*|___)$/.test(cur)
        ) {
          break;
        }
        paraLines.push(cur);
        i += 1;
      }
      elements.push(
        <p key={`${keyPrefix}-p-${chunkIdx}-${i}`} className="leading-[1.68]">
          {paraLines.map((pl, pIdx) => (
            <Fragment key={pIdx}>
              {pIdx > 0 && <br />}
              {renderInline(
                pl,
                `${keyPrefix}-pi-${chunkIdx}-${i}-${pIdx}`,
                showInlineCitations ? onCitationClick : null,
                citationState
              )}
            </Fragment>
          ))}
        </p>
      );
    }
  });

  return <div className="space-y-3">{elements}</div>;
}
