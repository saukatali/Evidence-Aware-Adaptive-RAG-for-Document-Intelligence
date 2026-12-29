// Lets `bg-surface/95` and friends work on colours that come from CSS variables
const token = (name) => `color-mix(in srgb, var(${name}) calc(<alpha-value> * 100%), transparent)`;

/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Inter"', '-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', 'Roboto', 'sans-serif'],
        display: ['"Manrope"', '"Inter"', '-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', 'sans-serif'],
        content: ['"Bricolage Grotesque"', '"Inter"', '-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', 'Roboto', 'sans-serif'],
        serif: ['"Manrope"', '"Inter"', '-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', 'sans-serif'],
        mono: ['"Inter"', '-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', 'sans-serif'],
      },
      fontSize: {
        xs: ['0.75rem', { lineHeight: '1.25rem' }],
        sm: ['0.875rem', { lineHeight: '1.45rem' }],
        base: ['0.9375rem', { lineHeight: '1.6rem' }],
        hero: ['var(--text-hero)', { lineHeight: 'var(--leading-hero)', letterSpacing: 'var(--tracking-hero)' }],
        h1: ['var(--text-h1)', { lineHeight: 'var(--leading-h1)', letterSpacing: 'var(--tracking-display)' }],
        h2: ['var(--text-section)', { lineHeight: 'var(--leading-section)', letterSpacing: 'var(--tracking-heading)' }],
        h3: ['var(--text-card)', { lineHeight: 'var(--leading-card)', letterSpacing: 'var(--tracking-card)' }],
        subheading: ['var(--text-subheading)', { lineHeight: 'var(--leading-subheading)', letterSpacing: 'var(--tracking-subheading)' }],
        body: ['var(--text-body)', { lineHeight: 'var(--leading-body)' }],
        nav: ['var(--text-nav)', { lineHeight: '1.4' }],
        btn: ['var(--text-button)', { lineHeight: '1.2' }],
        label: ['var(--text-label)', { lineHeight: '1.35' }],
        caption: ['var(--text-caption)', { lineHeight: '1.45' }],
      },
      colors: {
        canvas: token('--bg-canvas'),
        secondaryBg: token('--bg-secondary'),
        surface: token('--bg-surface'),
        elevated: token('--bg-elevated'),
        mutedSurface: token('--bg-muted'),
        borderSubtle: 'var(--border-subtle)',
        borderStrong: 'var(--border-strong)',
        ink: token('--text-primary'),
        inkSecondary: token('--text-secondary'),
        inkMuted: token('--text-muted'),
        inkSubtle: token('--text-subtle'),
        brand: token('--brand'),
        brandSecondary: token('--brand-secondary'),
        brandSolid: token('--brand-solid'),
      },
      // The 8, 12 and 18 percent tints used throughout the app are not in Tailwind's default scale
      opacity: { 8: '0.08', 12: '0.12', 18: '0.18' },
      boxShadow: {
        panel: 'var(--shadow-panel)',
        elevated: 'var(--shadow-elevated)',
      },
    },
  },
  plugins: [],
};
