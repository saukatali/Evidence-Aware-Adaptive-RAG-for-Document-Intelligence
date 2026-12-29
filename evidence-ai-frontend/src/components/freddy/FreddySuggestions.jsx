export default function FreddySuggestions({ suggestions, onSelect, disabled = false }) {
  if (!suggestions?.length) return null;

  return (
    <div className="flex flex-wrap gap-1.5" role="list" aria-label="Suggested questions">
      {suggestions.map((question) => (
        <button
          key={question}
          type="button"
          disabled={disabled}
          onClick={() => onSelect(question)}
          className="rounded-full border border-white/12 bg-white/[0.04] px-3 py-1.5 text-left text-[12px] font-medium text-[#e6e1d7] transition-colors hover:border-[#ff5729]/60 hover:bg-[#ff5729]/12 hover:text-white disabled:cursor-not-allowed disabled:opacity-50"
        >
          {question}
        </button>
      ))}
    </div>
  );
}

