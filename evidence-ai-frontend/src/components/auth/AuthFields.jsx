import { useId, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { AlertCircle, ArrowRight, Eye, EyeOff } from 'lucide-react';

const MICRO_EASE = [0.22, 1, 0.36, 1];

/** Labelled input with an inline error. `type="password"` adds an animated show/hide control. */
export function AuthField({ label, type = 'text', error, hint, value, onChange, inputRef, ...props }) {
  const id = useId();
  const [revealed, setRevealed] = useState(false);
  const isPassword = type === 'password';
  const note = error || hint;

  return (
    <div className={`auth-field ${error ? 'has-error' : ''}`}>
      <label htmlFor={id}>{label}</label>
      <div className="auth-input">
        <input
          {...props}
          id={id}
          ref={inputRef}
          type={isPassword && revealed ? 'text' : type}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          aria-invalid={Boolean(error)}
          aria-describedby={note ? `${id}-note` : undefined}
        />
        {isPassword && (
          <button
            type="button"
            className="auth-reveal"
            onClick={() => setRevealed((shown) => !shown)}
            aria-label={revealed ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
            aria-pressed={revealed}
          >
            <AnimatePresence mode="wait" initial={false}>
              <motion.span
                key={revealed ? 'hide' : 'show'}
                className="auth-reveal-icon"
                initial={{ opacity: 0, scale: 0.72, rotate: -14 }}
                animate={{ opacity: 1, scale: 1, rotate: 0 }}
                exit={{ opacity: 0, scale: 0.72, rotate: 14 }}
                transition={{ duration: 0.14, ease: MICRO_EASE }}
              >
                {revealed ? <EyeOff size={16} /> : <Eye size={16} />}
              </motion.span>
            </AnimatePresence>
          </button>
        )}
      </div>
      <AnimatePresence mode="wait" initial={false}>
        {note && (
          <motion.p
            key={error ? `err-${error}` : 'hint'}
            id={`${id}-note`}
            className={error ? 'auth-note is-error' : 'auth-note'}
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -3 }}
            transition={{ duration: 0.18, ease: MICRO_EASE }}
          >
            {note}
          </motion.p>
        )}
      </AnimatePresence>
    </div>
  );
}

export function AuthCheckbox({ name, checked, onChange, error, children }) {
  const id = useId();
  return (
    <div className={`auth-field ${error ? 'has-error' : ''}`}>
      <label className="auth-check">
        <input
          type="checkbox"
          name={name}
          checked={checked}
          onChange={(e) => onChange(e.target.checked)}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${id}-note` : undefined}
        />
        <span>{children}</span>
      </label>
      <AnimatePresence initial={false}>
        {error && (
          <motion.p
            key={error}
            id={`${id}-note`}
            className="auth-note is-error"
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -3 }}
            transition={{ duration: 0.18, ease: MICRO_EASE }}
          >
            {error}
          </motion.p>
        )}
      </AnimatePresence>
    </div>
  );
}

export function AuthAlert({ message }) {
  return (
    <div role="alert" aria-live="polite">
      <AnimatePresence initial={false}>
        {message && (
          <motion.div
            key={message}
            className="auth-alert"
            initial={{ opacity: 0, y: -6, scale: 0.985 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -4, scale: 0.985 }}
            transition={{ duration: 0.22, ease: MICRO_EASE }}
          >
            <AlertCircle size={16} aria-hidden="true" />
            <span>{message}</span>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export function AuthSubmit({ loading, loadingLabel, children }) {
  return (
    <button type="submit" className="auth-submit" disabled={loading} aria-busy={loading}>
      {loading ? (
        <>
          <span className="auth-spinner" aria-hidden="true" />
          <span>{loadingLabel}</span>
        </>
      ) : (
        <>
          <span>{children}</span>
          <ArrowRight size={16} aria-hidden="true" />
        </>
      )}
    </button>
  );
}
