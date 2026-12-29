import React, { useEffect, useRef, useState } from 'react';

const KEYBOARD_STEP = 16;

/**
 * Vertical IDE-style split handle supporting pointer dragging, visual grip states,
 * and accessible keyboard resizing without triggering text selection.
 */
export function ResizeHandle({
  side,
  currentWidth,
  minWidth,
  maxWidth,
  defaultWidth,
  onResize,
  onDragStateChange,
  ariaLabel,
  testId,
}) {
  const [isDragging, setIsDragging] = useState(false);
  const cleanupRef = useRef(null);

  useEffect(() => {
    return () => {
      if (cleanupRef.current) {
        cleanupRef.current();
      }
    };
  }, []);

  const handlePointerDown = (e) => {
    if (e.button !== 0 && e.pointerType === 'mouse') return;
    e.preventDefault();
    e.stopPropagation();

    const startX = e.clientX;
    const startWidth = currentWidth;
    const prevUserSelect = document.body.style.userSelect;
    const prevCursor = document.body.style.cursor;

    document.body.style.userSelect = 'none';
    document.body.style.cursor = 'col-resize';
    setIsDragging(true);
    onDragStateChange?.(true);

    try {
      e.currentTarget.setPointerCapture?.(e.pointerId);
    } catch {
      // Synthetic pointer events without active pointerId can safely continue via window listeners.
    }

    const handlePointerMove = (moveEvent) => {
      const deltaX = moveEvent.clientX - startX;
      // Left panel grows when dragging right (+deltaX); right panel grows when dragging left (-deltaX).
      const nextRaw = side === 'left' ? startWidth + deltaX : startWidth - deltaX;
      onResize(Math.max(minWidth, Math.min(maxWidth, Math.round(nextRaw))));
    };

    const cleanup = () => {
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerup', finishDrag);
      window.removeEventListener('pointercancel', finishDrag);
      document.body.style.userSelect = prevUserSelect;
      document.body.style.cursor = prevCursor;
      setIsDragging(false);
      onDragStateChange?.(false);
      cleanupRef.current = null;
    };

    function finishDrag() {
      cleanup();
    }

    cleanupRef.current = cleanup;
    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('pointerup', finishDrag);
    window.addEventListener('pointercancel', finishDrag);
  };

  const handleKeyDown = (e) => {
    let nextWidth = null;
    const growDelta = side === 'left' ? KEYBOARD_STEP : -KEYBOARD_STEP;

    if (e.key === 'ArrowRight') {
      nextWidth = currentWidth + growDelta;
    } else if (e.key === 'ArrowLeft') {
      nextWidth = currentWidth - growDelta;
    } else if (e.key === 'Home') {
      nextWidth = minWidth;
    } else if (e.key === 'End') {
      nextWidth = maxWidth;
    } else if (e.key === 'Enter') {
      nextWidth = defaultWidth;
    }

    if (nextWidth !== null) {
      e.preventDefault();
      onResize(Math.max(minWidth, Math.min(maxWidth, Math.round(nextWidth))));
    }
  };

  return (
    <div
      role="separator"
      tabIndex={0}
      aria-orientation="vertical"
      aria-label={ariaLabel}
      aria-valuenow={Math.round(currentWidth)}
      aria-valuemin={minWidth}
      aria-valuemax={maxWidth}
      data-testid={testId}
      data-dragging={isDragging ? 'true' : 'false'}
      onPointerDown={handlePointerDown}
      onDoubleClick={() => onResize(defaultWidth)}
      onKeyDown={handleKeyDown}
      title="Drag to resize • Double-click to reset"
      className="group relative flex-shrink-0 w-[10px] hidden lg:flex items-center justify-center cursor-col-resize select-none touch-none focus:outline-none focus-visible:ring-2 focus-visible:ring-brand/70 rounded-sm"
    >
      {/* Subtle vertical rule track */}
      <div
        className={`w-[2px] h-full rounded-full transition-colors duration-150 ${
          isDragging
            ? 'bg-brand shadow-[0_0_8px_rgba(242,79,39,0.35)]'
            : 'bg-borderSubtle group-hover:bg-brand/70 group-focus-visible:bg-brand'
        }`}
      />

      {/* Centered three-dot vertical grip pill */}
      <div
        className={`absolute inset-y-0 left-1/2 -translate-x-1/2 my-auto h-10 w-3.5 rounded-full flex flex-col items-center justify-center gap-1 border transition-all duration-150 ${
          isDragging
            ? 'bg-brand border-brand text-white scale-105 shadow-sm'
            : 'surface-panel border-borderSubtle text-inkMuted opacity-75 group-hover:opacity-100 group-hover:border-brand/60 group-hover:text-brand'
        }`}
      >
        <span className="w-1 h-1 rounded-full bg-current" />
        <span className="w-1 h-1 rounded-full bg-current" />
        <span className="w-1 h-1 rounded-full bg-current" />
      </div>
    </div>
  );
}

