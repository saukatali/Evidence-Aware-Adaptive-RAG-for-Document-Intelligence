import { useTheme } from '../../context/ThemeContext';

/**
 * Restrained architectural canvas background adapting cleanly to Light (Porcelain Paper)
 * and Dark (Obsidian Graphite) themes without distracting neon behind dense UI tables.
 */
export default function SceneBackground3D() {
  const { isDark } = useTheme();

  return (
    <div
      aria-hidden="true"
      className="fixed inset-0 -z-10 pointer-events-none overflow-hidden transition-colors duration-200"
      style={{ backgroundColor: 'var(--bg-canvas)' }}
    >
      <div
        className="absolute inset-0"
        style={{
          background: isDark
            ? 'radial-gradient(ellipse at 25% 0%, rgba(99, 102, 241, 0.08) 0%, transparent 52%), radial-gradient(ellipse at 85% 15%, rgba(6, 182, 212, 0.05) 0%, transparent 45%)'
            : 'radial-gradient(ellipse at 25% 0%, rgba(79, 70, 229, 0.06) 0%, transparent 50%), radial-gradient(ellipse at 85% 15%, rgba(8, 145, 178, 0.04) 0%, transparent 45%)',
        }}
      />
      <div
        className="absolute inset-0 opacity-60"
        style={{
          backgroundImage:
            'radial-gradient(var(--grid-line) 1px, transparent 1px)',
          backgroundSize: '28px 28px',
        }}
      />
    </div>
  );
}
