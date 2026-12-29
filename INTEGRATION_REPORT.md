# EvidenceAI integration report

## Architecture

One React application, one router, one login. `evidence-ai-frontend` is still the runtime.

- `src/landing/` holds the original homepage: `landing.html`, `landing.css`, `particleField.js` (the WebGL engine) and `initLanding.js` (GSAP, interactions, live preview). `Landing.jsx` starts them when `/` opens and takes them down when it closes.
- `src/components/auth/` and `src/styles/auth.css` hold the shared sign-in and registration frame.
- `src/index.css` and `tailwind.config.js` hold the brand tokens for the light and dark themes.
- `public/vendor/` holds GSAP and ScrollTrigger. `src/assets/fonts/` holds the fonts. Nothing loads from a CDN.

## Routes and authentication

- `/` is now public and shows the homepage. Every other address is unchanged.
- All "Get Started" and "Sign In" links go to `/login`. A visitor who is already signed in lands on `/dashboard`.
- The old "no backend connected" pop-up is gone, along with homepage text that was only true without a backend.
- `AuthContext`, the JWT handling and the API contracts are kept. Three additions:
  - An expired session no longer pushes homepage visitors to `/login`.
  - "Keep me signed in" now works. When it is off, the session ends when the browser closes.
  - `VITE_API_BASE_URL` may be empty, which calls the API on the website's own address.
- The demo email and password are no longer pre-filled.

## Features preserved

Documents, upload, document viewer, slide study tools, AI assistant (context selection, modes, memory, claims, citations, copy, regenerate, sessions), evidence verification, comparison, search, history, exports, analytics, live benchmark, settings, both themes.

Changed in form:

- The dashboard's rotating 3D topology is now a still map of the same documents and similarity links.
- The assistant's rotating 3D orb is now a simple mark and a loading ring. The old 3D components are still in `src/components/three/`, unused.

## Figures on the dashboard and Analytics page

`evidence-ai-backend/app/services/analytics_service.py` returns several invented values. The backend was not changed. Instead:

- Questions per day, claims per status and documents per format are now counted from real records.
- Coverage, latency, faithfulness and citation accuracy show a dash until there is data.
- Precision (89.4%), recall (86.1%), MRR (0.842) and the method comparison are constants in the backend. They are labelled "Reference value" until you run the live benchmark, which replaces them with measured results.

## Animation and performance

- One particle population and one canvas, as before. The quality governor is unchanged.
- Leaving the homepage stops its loop, timers, listeners and GSAP triggers, removes its stylesheet and releases the WebGL context.
- The sign-in background is a small 2D canvas limited to 30 frames per second. It stops when the tab is hidden and stays still under reduced motion.
- The dashboard runs no animation loop once loaded, and the application no longer loads Three.js.
- Each page is a separate download.
- Fixed: the app's WebGL check used to leave a graphics context open.

## Tests run

Browser journey in Chrome, on the development server and on the production build served from one address, against the real FastAPI backend:

- Homepage: particles, morphing down and up, same population throughout, magnetic buttons, spotlight, every call to action, mobile menu, clean teardown.
- Accounts: validation, wrong password, registration, login, refresh, logout, protected pages.
- Application: direct refresh of every page in both themes, upload, assistant answer, claims, evidence panel, regenerate, viewer, comparison, export download, benchmark, no sideways scrolling at 390 px.

Homepage fidelity: compared with the original element by element at 1440 px and 390 px, no style differences.

| Check | Result |
|---|---|
| Frontend unit tests | 23 of 23 pass (16 existing, 7 new) |
| Lint | No errors, 20 warnings, the same count as before |
| Production build | Succeeds |
| Backend tests on SQLite | 44 of 46 pass, on unmodified backend code |

The two backend failures come from using SQLite instead of PostgreSQL: one needs pgvector, the other needs the database to clear references when a document is deleted. `test_live_rag.py` was left out of that run because it needs a running server.

## Not tested

- PostgreSQL with pgvector. Tests used SQLite.
- Live Gemini answers. The key was left blank, so the assistant used its built-in source-passage answers.
- Frame rate on a real graphics card, including the Galaxy Book4. Tests used software rendering.
- Microsoft Edge.

## Needs attention

1. The project archive contains a live Gemini API key in `evidence-ai-backend/.env`. Replace the key if you have shared that archive.
2. `storage/uploads` contains a personal CV, and `storage/evidenceai.db` is tracked by Git.
3. Saving a profile in Settings only updates this browser. The backend has no endpoint for it, so a refresh restores the old values.

## Serving from one address

Build with `VITE_API_BASE_URL` empty, then serve `dist` with `/api` forwarded to FastAPI and unknown addresses returning `index.html`. `npm run preview` does this locally.

## Files

### Created

- `public/vendor`
- `src/assets/fonts`
- `src/components/auth`
- `src/components/charts`
- `src/components/common/ScrollToTop.jsx`
- `src/components/documents/CorpusMap.jsx`
- `src/landing`
- `src/services/apiBase.js`
- `src/styles`
- `src/utils/authForm.js`
- `src/utils/workspaceActivity.js`
- `tests/authForm.test.mjs`
- `tests/workspaceActivity.test.mjs`

### Modified

- `index.html`
- `src/App.jsx`
- `src/components/assistant/ResizeHandle.jsx`
- `src/components/common/AdaptivePipelineModal.jsx`
- `src/components/common/EmptyState.jsx`
- `src/components/common/ErrorBoundary.jsx`
- `src/components/common/EvidenceBadge.jsx`
- `src/components/common/LoadingSpinner.jsx`
- `src/components/common/Logo.jsx`
- `src/components/common/StatusBadge.jsx`
- `src/components/documents/UploadModal.jsx`
- `src/components/layout/AppLayout.jsx`
- `src/components/layout/Sidebar.jsx`
- `src/components/layout/Topbar.jsx`
- `src/components/motion/PageTransition.jsx`
- `src/components/motion/TiltCard.jsx`
- `src/components/ppt/PPTStudyStudio.jsx`
- `src/components/ppt/SlideKnowledgeGraph.jsx`
- `src/context/AuthContext.jsx`
- `src/index.css`
- `src/main.jsx`
- `src/pages/Analytics.jsx`
- `src/pages/Assistant.jsx`
- `src/pages/ChatHistory.jsx`
- `src/pages/Dashboard.jsx`
- `src/pages/DocumentViewer.jsx`
- `src/pages/Documents.jsx`
- `src/pages/EvidenceCenter.jsx`
- `src/pages/ExportCenter.jsx`
- `src/pages/GlobalSearch.jsx`
- `src/pages/Login.jsx`
- `src/pages/Register.jsx`
- `src/pages/Settings.jsx`
- `src/services/api.js`
- `src/services/authService.js`
- `src/utils/useSceneCapability.js`
- `tailwind.config.js`
- `vite.config.js`
