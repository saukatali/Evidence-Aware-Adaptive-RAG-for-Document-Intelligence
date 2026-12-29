/**
 * Where the FastAPI backend lives. Leave VITE_API_BASE_URL empty to call it on the same origin as
 * the website (a reverse proxy, or Vite's own /api proxy); leave it unset for local development.
 */
export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000').replace(/\/+$/, '');
