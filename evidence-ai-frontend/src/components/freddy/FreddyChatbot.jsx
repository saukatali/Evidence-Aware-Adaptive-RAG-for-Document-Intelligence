import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { RotateCcw, X } from 'lucide-react';
import FreddyAvatar from './FreddyAvatar';
import FreddyChatMessage from './FreddyChatMessage';
import FreddyChatInput from './FreddyChatInput';
import FreddySuggestions from './FreddySuggestions';
import { FREDDY_SUGGESTIONS, askFreddy } from '../../services/freddyService';

const EASE_OUT = [0.22, 1, 0.36, 1];
const EDGE_GAP = 12;
const DRAG_THRESHOLD_PX = 6;

const WELCOME_MESSAGE = {
  id: 'welcome',
  role: 'assistant',
  content:
    "Hi! I'm Freddy, your EvidenceAI assistant. Ask me how adaptive retrieval, claim verification, citations, or getting started works.",
  avatarState: 'happy',
};

function clampPosition(x, y, elWidth, elHeight) {
  const maxX = Math.max(EDGE_GAP, window.innerWidth - elWidth - EDGE_GAP);
  const maxY = Math.max(EDGE_GAP, window.innerHeight - elHeight - EDGE_GAP);
  return {
    x: Math.min(Math.max(EDGE_GAP, x), maxX),
    y: Math.min(Math.max(EDGE_GAP, y), maxY),
  };
}

function computePanelStyle(buttonRect) {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const isMobile = vw < 640;

  if (isMobile) {
    const width = Math.min(420, vw - EDGE_GAP * 2);
    const height = Math.max(300, vh - 100);
    return {
      width: `${width}px`,
      height: `${height}px`,
      right: `${EDGE_GAP}px`,
      bottom: '80px',
    };
  }

  const width = Math.min(420, vw - 48);
  const height = Math.min(650, vh - 108);

  if (!buttonRect) {
    return {
      width: `${width}px`,
      height: `${height}px`,
      right: '24px',
      bottom: '90px',
    };
  }

  const gap = 12;
  // Align to the button's horizontal side that keeps the panel inside the viewport
  const onRightHalf = buttonRect.left + buttonRect.width / 2 >= vw / 2;
  let left = onRightHalf ? buttonRect.right - width : buttonRect.left;
  left = Math.min(Math.max(EDGE_GAP, left), Math.max(EDGE_GAP, vw - width - EDGE_GAP));

  // Prefer opening above the launcher; flip below if there isn't enough space above
  const spaceAbove = buttonRect.top - gap - EDGE_GAP;
  const spaceBelow = vh - buttonRect.bottom - gap - EDGE_GAP;
  let top;
  if (spaceAbove >= height || spaceAbove >= spaceBelow) {
    top = buttonRect.top - gap - height;
  } else {
    top = buttonRect.bottom + gap;
  }
  top = Math.min(Math.max(EDGE_GAP, top), Math.max(EDGE_GAP, vh - height - EDGE_GAP));

  return {
    width: `${width}px`,
    height: `${height}px`,
    left: `${Math.round(left)}px`,
    top: `${Math.round(top)}px`,
  };
}

/**
 * Interactive floating welcome assistant mounted exclusively on the EvidenceAI landing page.
 *
 * Uses `motion.div` / `div` (never `<section>` / `<footer>` / `<h2>`) so the homepage's
 * un-scoped element rules in `landing.css` cannot shrink, pad, or distort the panel layout.
 * The floating launcher is draggable with Pointer Events when closed, clamped inside the viewport.
 */
export default function FreddyChatbot() {
  const [isOpen, setIsOpen] = useState(false);
  const [messages, setMessages] = useState([WELCOME_MESSAGE]);
  const [input, setInput] = useState('');
  const [isThinking, setIsThinking] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [mood, setMood] = useState('idle');

  // `launcherPos` stays null until the user drags Freddy, preserving exact default bottom-right CSS
  const [launcherPos, setLauncherPos] = useState(null);
  const [isDragging, setIsDragging] = useState(false);
  const [panelStyle, setPanelStyle] = useState(() =>
    typeof window !== 'undefined' ? computePanelStyle(null) : {}
  );

  const launcherRef = useRef(null);
  const avatarRef = useRef(null);
  const messagesEndRef = useRef(null);
  const moodTimerRef = useRef(null);
  const dragRef = useRef({
    active: false,
    moved: false,
    pointerId: null,
    startX: 0,
    startY: 0,
    originX: 0,
    originY: 0,
    width: 0,
    height: 0,
    lastX: 0,
    lastY: 0,
  });
  const suppressClickRef = useRef(false);

  const currentAvatarState = isThinking ? 'thinking' : isListening ? 'listening' : mood;

  const refreshPanelAnchor = useCallback(() => {
    const rect = launcherRef.current?.getBoundingClientRect() || null;
    setPanelStyle(computePanelStyle(launcherPos ? rect : null));
  }, [launcherPos]);

  useLayoutEffect(() => {
    if (isOpen) {
      refreshPanelAnchor();
    }
  }, [isOpen, refreshPanelAnchor]);

  useEffect(() => {
    if (isOpen) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }
  }, [messages, isThinking, isOpen]);

  useEffect(() => {
    return () => {
      if (moodTimerRef.current) clearTimeout(moodTimerRef.current);
    };
  }, []);

  // Re-clamp dragged launcher & re-anchor open panel when viewport resizes
  useEffect(() => {
    const handleResize = () => {
      const btn = launcherRef.current;
      if (launcherPos && btn) {
        const rect = btn.getBoundingClientRect();
        const next = clampPosition(launcherPos.x, launcherPos.y, rect.width, rect.height);
        if (next.x !== launcherPos.x || next.y !== launcherPos.y) {
          setLauncherPos(next);
        }
      }
      if (isOpen) {
        const rect = btn?.getBoundingClientRect() || null;
        setPanelStyle(computePanelStyle(launcherPos ? rect : null));
      }
    };

    window.addEventListener('resize', handleResize, { passive: true });
    return () => window.removeEventListener('resize', handleResize);
  }, [launcherPos, isOpen]);

  const flashMood = (nextMood, ms = 3600) => {
    setMood(nextMood);
    if (moodTimerRef.current) clearTimeout(moodTimerRef.current);
    if (nextMood !== 'idle') {
      moodTimerRef.current = setTimeout(() => setMood('idle'), ms);
    }
  };

  const handlePointerDown = (e) => {
    // Only drag when closed and with primary mouse button (or touch/pen)
    if (isOpen || (e.pointerType === 'mouse' && e.button !== 0)) return;
    const btn = launcherRef.current;
    if (!btn) return;

    const rect = btn.getBoundingClientRect();
    dragRef.current = {
      active: true,
      moved: false,
      pointerId: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      originX: rect.left,
      originY: rect.top,
      width: rect.width,
      height: rect.height,
      lastX: rect.left,
      lastY: rect.top,
    };

    try {
      btn.setPointerCapture(e.pointerId);
    } catch {
      // Ignore if pointer capture is unavailable in older environments
    }
  };

  const handlePointerMove = (e) => {
    const drag = dragRef.current;
    if (!drag.active || drag.pointerId !== e.pointerId) return;

    const dx = e.clientX - drag.startX;
    const dy = e.clientY - drag.startY;

    if (!drag.moved && Math.hypot(dx, dy) < DRAG_THRESHOLD_PX) return;

    if (!drag.moved) {
      drag.moved = true;
      setIsDragging(true);
    }

    const next = clampPosition(drag.originX + dx, drag.originY + dy, drag.width, drag.height);
    drag.lastX = next.x;
    drag.lastY = next.y;

    // Move DOM node directly during drag for zero-lag 60fps feedback (no React re-render per pixel)
    const btn = launcherRef.current;
    if (btn) {
      btn.style.transition = 'none';
      btn.style.right = 'auto';
      btn.style.bottom = 'auto';
      btn.style.left = `${next.x}px`;
      btn.style.top = `${next.y}px`;
    }
  };

  const finishDrag = (e) => {
    const drag = dragRef.current;
    if (!drag.active || drag.pointerId !== e.pointerId) return;

    const btn = launcherRef.current;
    if (btn) {
      try {
        if (btn.hasPointerCapture(e.pointerId)) {
          btn.releasePointerCapture(e.pointerId);
        }
      } catch {
        // Ignore safely
      }
      btn.style.transition = '';
    }

    drag.active = false;
    drag.pointerId = null;

    if (drag.moved) {
      suppressClickRef.current = true;
      setIsDragging(false);
      setLauncherPos({ x: Math.round(drag.lastX), y: Math.round(drag.lastY) });
      // Reset flag right after the browser dispatches the trailing click event
      setTimeout(() => {
        suppressClickRef.current = false;
      }, 60);
    }
  };

  const handleLauncherClick = () => {
    if (suppressClickRef.current) {
      suppressClickRef.current = false;
      return;
    }
    setIsOpen((prev) => {
      const next = !prev;
      if (next) flashMood('happy', 2600);
      return next;
    });
  };

  const handleSend = async (rawText) => {
    const text = (rawText ?? input).trim();
    if (!text || isThinking) return;

    const userMessage = {
      id: `user-${Date.now()}`,
      role: 'user',
      content: text,
    };

    const nextHistory = [...messages, userMessage];
    setMessages(nextHistory);
    setInput('');
    setIsListening(false);
    setIsThinking(true);

    try {
      const response = await askFreddy(text, nextHistory);
      const replyState = response.state || 'happy';
      setMessages((prev) => [
        ...prev,
        {
          id: `assistant-${Date.now()}`,
          role: 'assistant',
          content: response.reply,
          avatarState: replyState,
        },
      ]);
      flashMood(replyState);
      avatarRef.current?.poke?.(replyState === 'excited' ? 'bounce' : 'nod');
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          id: `error-${Date.now()}`,
          role: 'assistant',
          content: 'Sorry, something went wrong while preparing my reply. Please try asking again.',
          avatarState: 'confused',
        },
      ]);
      flashMood('confused');
    } finally {
      setIsThinking(false);
    }
  };

  const handleReset = () => {
    setMessages([WELCOME_MESSAGE]);
    setInput('');
    setIsListening(false);
    setIsThinking(false);
    flashMood('happy', 2400);
    avatarRef.current?.poke?.('nod');
  };

  const hasUserMessages = messages.some((m) => m.role === 'user');

  const launcherInlineStyle = launcherPos
    ? {
        left: `${launcherPos.x}px`,
        top: `${launcherPos.y}px`,
        right: 'auto',
        bottom: 'auto',
        transition: isDragging
          ? 'none'
          : 'left 0.18s cubic-bezier(0.22, 1, 0.36, 1), top 0.18s cubic-bezier(0.22, 1, 0.36, 1), transform 0.18s ease, border-color 0.2s ease',
      }
    : undefined;

  return (
    <div className="box-border" style={{ fontFamily: 'var(--font-sans)' }}>
      <AnimatePresence>
        {isOpen && (
          <motion.div
            role="dialog"
            aria-modal="false"
            aria-labelledby="freddy-dialog-title"
            initial={{ opacity: 0, y: 16, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 12, scale: 0.97 }}
            transition={{ duration: 0.22, ease: EASE_OUT }}
            style={panelStyle}
            className="fixed z-[80] box-border flex flex-col overflow-hidden rounded-[18px] border border-white/12 bg-[#0d0d0d]/95 p-0 text-[#f4f0ea] shadow-[0_28px_80px_-16px_rgba(0,0,0,0.92)] backdrop-blur-xl"
          >
            {/* Header */}
            <div className="box-border flex h-[68px] w-full flex-none items-center justify-between gap-2 border-b border-white/10 bg-[#121212]/95 px-4">
              <div className="flex min-w-0 flex-1 items-center gap-3">
                <div className="relative flex h-11 w-11 flex-none items-center justify-center overflow-visible rounded-full border border-[#ff5729]/30 bg-[#1a1513]">
                  <FreddyAvatar
                    ref={avatarRef}
                    state={currentAvatarState}
                    size={40}
                    followPointer={true}
                    ariaLabel="Freddy AI Assistant"
                  />
                  <span
                    className="absolute bottom-0 right-0 h-2.5 w-2.5 rounded-full border-2 border-[#121212] bg-emerald-400"
                    title="Online"
                  />
                </div>
                <div className="min-w-0 flex-1">
                  <div
                    id="freddy-dialog-title"
                    className="truncate text-[15px] font-bold leading-tight text-white"
                    style={{ fontFamily: 'var(--font-content, var(--font-display))' }}
                  >
                    Meet Freddy
                  </div>
                  <div className="mt-0.5 truncate text-[12px] leading-tight text-[#aaa49d]">
                    {isThinking
                      ? 'Thinking...'
                      : isListening
                        ? 'Listening...'
                        : 'Your EvidenceAI Assistant'}
                  </div>
                </div>
              </div>

              <div className="flex flex-none items-center gap-1">
                <button
                  type="button"
                  onClick={handleReset}
                  title="New conversation"
                  aria-label="Start a new conversation"
                  className="flex h-8 w-8 items-center justify-center rounded-lg border-0 bg-transparent text-[#aaa49d] transition-colors hover:bg-white/[0.08] hover:text-white"
                >
                  <RotateCcw size={15} />
                </button>
                <button
                  type="button"
                  onClick={() => setIsOpen(false)}
                  title="Minimize chat"
                  aria-label="Close Freddy chat"
                  className="flex h-8 w-8 items-center justify-center rounded-lg border-0 bg-transparent text-[#aaa49d] transition-colors hover:bg-white/[0.08] hover:text-white"
                >
                  <X size={16} />
                </button>
              </div>
            </div>

            {/* Scrollable Messages Area */}
            <div className="box-border w-full flex-1 min-w-0 space-y-3.5 overflow-y-auto overflow-x-hidden px-4 py-4">
              {!hasUserMessages && (
                <div className="mb-2 flex flex-col items-center rounded-xl border border-white/8 bg-white/[0.03] px-4 py-4 text-center">
                  <div className="mb-2 overflow-visible">
                    <FreddyAvatar
                      state={currentAvatarState}
                      size={74}
                      followPointer={true}
                      ariaLabel="Freddy waving hello"
                    />
                  </div>
                  <div
                    className="text-[15px] font-bold leading-snug text-white"
                    style={{ fontFamily: 'var(--font-content, var(--font-display))' }}
                  >
                    Meet Freddy, Your EvidenceAI Assistant
                  </div>
                  <div className="mt-1 text-[12.5px] leading-relaxed text-[#aaa49d]">
                    Your document intelligence companion is here to help before you sign in.
                  </div>
                </div>
              )}

              {messages.map((msg) => (
                <FreddyChatMessage key={msg.id} message={msg} />
              ))}

              {isThinking && (
                <div className="flex w-full items-start gap-2.5">
                  <div className="mt-0.5 flex h-7 w-7 flex-none items-center justify-center overflow-visible rounded-full border border-white/10 bg-[#181818]">
                    <FreddyAvatar state="thinking" size={24} ariaLabel="Freddy thinking" />
                  </div>
                  <div className="flex items-center gap-1 rounded-2xl rounded-bl-md border border-white/10 bg-[#171717] px-3.5 py-3">
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#ff5729] [animation-delay:-0.3s]" />
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#ff5729] [animation-delay:-0.15s]" />
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#ff5729]" />
                  </div>
                </div>
              )}

              <div ref={messagesEndRef} />
            </div>

            {/* Suggestions + Input Dock */}
            <div className="box-border w-full flex-none space-y-2.5 border-t border-white/10 bg-[#101010] px-3.5 pb-3.5 pt-2.5">
              {!hasUserMessages && (
                <FreddySuggestions
                  suggestions={FREDDY_SUGGESTIONS}
                  onSelect={handleSend}
                  disabled={isThinking}
                />
              )}
              <FreddyChatInput
                value={input}
                onChange={setInput}
                onSend={() => handleSend()}
                onTypingChange={setIsListening}
                disabled={isThinking}
              />
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Draggable Compact Floating Launcher Button */}
      <button
        ref={launcherRef}
        type="button"
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={finishDrag}
        onPointerCancel={finishDrag}
        onClick={handleLauncherClick}
        style={launcherInlineStyle}
        aria-label={
          isOpen
            ? 'Close Freddy AI assistant'
            : 'Open Freddy AI assistant (drag to reposition)'
        }
        aria-expanded={isOpen}
        className={`fixed bottom-4 right-3 z-[80] flex h-14 select-none touch-none items-center gap-2.5 rounded-full border border-white/15 bg-[#121212]/95 pl-2.5 pr-4 text-white shadow-[0_14px_40px_-10px_rgba(0,0,0,0.85),0_0_0_1px_rgba(255,87,41,0.18)] backdrop-blur-md sm:bottom-6 sm:right-6 ${
          isOpen
            ? 'cursor-pointer hover:border-[#ff5729]/60'
            : isDragging
              ? 'scale-[1.04] cursor-grabbing border-[#ff5729]/75'
              : 'cursor-grab hover:scale-[1.03] hover:border-[#ff5729]/60 active:scale-[0.98]'
        }`}
      >
        <span className="pointer-events-none relative flex h-10 w-10 flex-none items-center justify-center overflow-visible">
          <FreddyAvatar
            state={isOpen ? 'happy' : 'idle'}
            size={38}
            followPointer={!isOpen && !isDragging}
            ariaLabel="Freddy"
          />
          <span className="absolute bottom-0 right-0 h-2.5 w-2.5 rounded-full border-2 border-[#121212] bg-emerald-400" />
        </span>
        <span className="pointer-events-none text-left">
          <span className="block text-[13px] font-semibold leading-tight text-white">
            Ask Freddy
          </span>
          <span className="hidden text-[11px] leading-tight text-[#aaa49d] sm:block">
            {isOpen ? 'Click to close' : 'Online · AI Guide'}
          </span>
        </span>
      </button>
    </div>
  );
}
