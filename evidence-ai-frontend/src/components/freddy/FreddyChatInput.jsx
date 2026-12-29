import { useRef } from 'react';
import { Send } from 'lucide-react';

export default function FreddyChatInput({
  value,
  onChange,
  onSend,
  onTypingChange,
  disabled = false,
  placeholder = 'Ask Freddy about EvidenceAI...',
}) {
  const typingTimerRef = useRef(null);

  const handleChange = (e) => {
    const next = e.target.value;
    onChange(next);
    onTypingChange?.(next.trim().length > 0);
    if (typingTimerRef.current) clearTimeout(typingTimerRef.current);
    typingTimerRef.current = setTimeout(() => {
      onTypingChange?.(false);
    }, 1800);
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (value.trim() && !disabled) {
        onTypingChange?.(false);
        onSend();
      }
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    if (value.trim() && !disabled) {
      onTypingChange?.(false);
      onSend();
    }
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="flex items-center gap-2 rounded-xl border border-white/12 bg-[#161616] px-2 py-1.5 focus-within:border-[#ff5729]/70 focus-within:ring-2 focus-within:ring-[#ff5729]/20"
    >
      <input
        type="text"
        value={value}
        onChange={handleChange}
        onKeyDown={handleKeyDown}
        disabled={disabled}
        placeholder={placeholder}
        aria-label="Message Freddy"
        className="min-w-0 flex-1 bg-transparent px-2 py-1.5 text-[13.5px] text-[#f4f0ea] placeholder:text-[#8c867f] focus:outline-none disabled:opacity-60"
      />
      <button
        type="submit"
        disabled={disabled || !value.trim()}
        aria-label="Send message"
        className="flex h-8 w-8 flex-none items-center justify-center rounded-lg bg-[#ff5729] text-white transition-colors hover:bg-[#ff6d45] disabled:cursor-not-allowed disabled:opacity-40"
      >
        <Send size={15} />
      </button>
    </form>
  );
}

