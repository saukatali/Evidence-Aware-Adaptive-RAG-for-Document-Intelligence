import { useId } from 'react';
import './EvidenceAILogo.css';

/**
 * EvidenceAI premium flying eagle brand emblem (facing right, wide spread wings).
 * Strictly separated vector layers:
 *   1. eagle-wing-back   (far wing sweeping up-right, deeper crimson depth)
 *   2. eagle-tail        (graceful fanned tail ribbons)
 *   3. eagle-body        (aerodynamic fuselage, swept neck hackles, hooked beak)
 *   4. eagle-wing-front  (near wing sweeping wide up-left, layered golden-orange feathers)
 */
export default function EvidenceAIIcon({
  size = 44,
  animated = false,
  cinematic = false,
  flying = true,
  className = '',
}) {
  const uid = useId().replace(/:/g, '');
  const backGrad = `${uid}-ew-back`;
  const tailGrad = `${uid}-ew-tail`;
  const bodyGrad = `${uid}-ew-body`;
  const headGrad = `${uid}-ew-head`;
  const frontGrad = `${uid}-ew-front`;
  const covertGrad = `${uid}-ew-covert`;

  const height = Math.round((size * 100) / 120);

  return (
    <svg
      viewBox="0 0 120 100"
      width={size}
      height={height}
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      overflow="visible"
      aria-hidden="true"
      focusable="false"
      className={[
        'ev-icon-svg',
        'ev-icon-img',
        'eagle-svg',
        flying ? 'eagle-svg--flying' : '',
        animated ? 'ev-icon--animated' : '',
        cinematic ? 'ev-icon--cinematic' : '',
        className,
      ]
        .filter(Boolean)
        .join(' ')}
    >
      <defs>
        <linearGradient id={backGrad} x1="15%" y1="95%" x2="88%" y2="5%">
          <stop offset="0%" stopColor="#8A1706" />
          <stop offset="48%" stopColor="#C82E12" />
          <stop offset="86%" stopColor="#EA4E1A" />
          <stop offset="100%" stopColor="#FF9624" />
        </linearGradient>
        <linearGradient id={tailGrad} x1="92%" y1="8%" x2="8%" y2="95%">
          <stop offset="0%" stopColor="#9E1D08" />
          <stop offset="44%" stopColor="#DF3E16" />
          <stop offset="80%" stopColor="#FF841A" />
          <stop offset="100%" stopColor="#FFC82C" />
        </linearGradient>
        <linearGradient id={bodyGrad} x1="5%" y1="82%" x2="96%" y2="18%">
          <stop offset="0%" stopColor="#9E1D08" />
          <stop offset="40%" stopColor="#D93814" />
          <stop offset="78%" stopColor="#F25422" />
          <stop offset="100%" stopColor="#FF8A1E" />
        </linearGradient>
        <linearGradient id={headGrad} x1="0%" y1="75%" x2="100%" y2="20%">
          <stop offset="0%" stopColor="#F25422" />
          <stop offset="34%" stopColor="#FF8A1E" />
          <stop offset="76%" stopColor="#FFC82C" />
          <stop offset="100%" stopColor="#FFE374" />
        </linearGradient>
        <linearGradient id={frontGrad} x1="92%" y1="95%" x2="6%" y2="4%">
          <stop offset="0%" stopColor="#B8240C" />
          <stop offset="32%" stopColor="#F25422" />
          <stop offset="72%" stopColor="#FF841A" />
          <stop offset="100%" stopColor="#FFC82C" />
        </linearGradient>
        <linearGradient id={covertGrad} x1="95%" y1="92%" x2="10%" y2="6%">
          <stop offset="0%" stopColor="#E64618" />
          <stop offset="50%" stopColor="#FF8A1E" />
          <stop offset="100%" stopColor="#FFE068" />
        </linearGradient>
      </defs>

      <g className="eagle-lift">
        {/* 1. Far/Back Wing sweeping high behind shoulder */}
        <g className="eagle-wing-back">
          <path d="M55 46 C54 32 61 18 76 6 C81 2.2 85.5 2.4 87.5 5 C81.5 10.6 77.5 16.5 75.5 22.2 C81.2 16.8 87.2 13 92.2 12 C84.8 18.8 79 26.2 76.2 32.5 C80.2 29.6 84.5 27.6 88 27.2 C79.8 34 73.2 41 67.5 47 Z" fill={`url(#${backGrad})`} />
          <path d="M55 46 C52 33 54 20 62 10 C61 20 60 32 60 44 Z" fill="#8C1705" />
          <path d="M62 44 C64 30 71 16 84.5 5.2 C81 13.5 75.5 26 68.5 42 Z" fill="#FF9E26" opacity="0.52" />
        </g>

        {/* 2. Fanned Sweeping Tail */}
        <g className="eagle-tail">
          <path d="M48 56 C35 61 22 68 10 77 C23 74 36 68 49 61 Z" fill="#9E1D08" />
          <path d="M50 58 C37 64 25 73 15 84 C30 78 42 70 53 62 Z" fill={`url(#${tailGrad})`} />
          <path d="M52 60 C42 68 33 77 24 88 C38 80 48 71 56 62 Z" fill={`url(#${tailGrad})`} />
          <path d="M51 59 C42 68 34 76 26 85.5 C36 77 45 68 53.5 60 Z" fill="#FFD148" opacity="0.55" />
        </g>

        {/* 3. Aerodynamic Torso, Swept Neck Hackles, Fierce Head & Hooked Beak */}
        <g className="eagle-body">
          <path d="M44 58 C51 46 63 39 76 39 C81 35 87 32.2 94.5 31.8 C101 31.5 106.5 34 109.5 37.8 C112 40.5 113.2 43.2 113.2 45.2 C110.2 42 106.4 40.4 102.2 40.6 C99.5 40.8 97 41.8 95 43.4 C93.2 48.2 89.2 53.5 82.8 58 C74.5 64 62.5 67 51.5 63.8 C48 62.8 45.5 60.8 44 58 Z" fill={`url(#${bodyGrad})`} />
          <path d="M46 59 C54 64.5 65 65.5 76 61.2 C84.5 57.8 90.8 51.6 94 45 C88 51.2 80.5 56 71.2 58.6 C61.5 61.2 52.8 61 46 59 Z" fill="#8A1706" opacity="0.8" />
          <path d="M72 41.5 C77 35 85 31.8 94.5 31.8 C101 31.5 106.5 34 109.5 37.8 C104.5 38.2 99.8 39.2 95.8 41.4 C93.6 43.6 90.8 45.4 87.6 46.2 C89.2 44.2 89.8 42.6 89.4 41.6 C85.8 43.8 82 44.8 78.2 44.8 C80.2 43.1 81 41.8 80.8 40.8 C78 42 74.8 42.2 72 41.5 Z" fill={`url(#${headGrad})`} />
          <path d="M77 37.8 C83.5 33.4 91.5 31.8 99.2 32.6 C106.5 33.4 111.6 37.6 113.2 45.2 C110.2 41.2 105.8 38.6 99.5 37.8 C92 36.8 84 37.2 77 37.8 Z" fill="#FFE27A" opacity="0.84" />
          <path d="M98.5 41.4 C102.5 39.6 106.8 39.6 110.6 41.6 C106.8 41.2 102.8 41.5 98.5 41.4 Z" fill="#6E1304" />
          <path d="M92.5 36 C95.6 34.4 99.2 34.8 101 36.4 C98.2 36.8 95 36.9 92.5 36 Z" fill="#5A1003" />
          <path d="M91.5 35.1 C94.8 33.3 98.8 33.4 101.6 35.2" stroke="#FFE890" strokeWidth="0.7" strokeLinecap="round" opacity="0.85" />
        </g>

        {/* 4. Near/Front Wing sweeping wide upward-left with sculpted primary scythes */}
        <g className="eagle-wing-front">
          <path d="M65 50 C55 34 39 19 18 9 C13 6.5 9 4.8 6 4 C14 14 23 26 30 37 C23 36 16 36 12 37 C21 43 32 48 44 52 C35 51 26 50 19 49 C32 54 46 56 59 54 C62 53 64 51.8 65 50 Z" fill="#B8240C" />
          <path d="M63 49 C49 30 31 15 6 4 C23 16 40 31 54 48 Z" fill={`url(#${frontGrad})`} />
          <path d="M61 49 C45 33 26 20 5 13 C23 23 40 36 53 49 Z" fill={`url(#${frontGrad})`} />
          <path d="M60 50 C43 39 25 30 8 25 C24 33 41 42 54 51 Z" fill={`url(#${frontGrad})`} />
          <path d="M59 51 C43 44 27 38 12 37 C28 43 43 49 55 53 Z" fill="#D93814" />
          <path d="M66 50 C58 34 42 18 18 8 C13 5.8 9.2 4.5 6 4 C22 14 38 29 49 45.5 C53.8 52 60 53.2 66 50 Z" fill={`url(#${covertGrad})`} />
          <path d="M62 50 C50 39 36 29 22 21 C34 31 45 41 55 50.5 C57.8 52 60 52 62 50 Z" fill="#C82E12" opacity="0.52" />
          <path d="M65 48.5 C56 32.5 40 17 17.5 7.5 C13.2 5.6 9.2 4.5 6 4 C21.5 12 38 25 53 41.5 C57.8 46.8 61.8 49.2 65 48.5 Z" fill="#FFE682" opacity="0.76" />
        </g>
      </g>
    </svg>
  );
}
