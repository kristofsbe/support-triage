/** Base URL of the FastAPI backend (build-time `VITE_API_URL`). */
export const API_URL: string = (import.meta.env.VITE_API_URL ?? "http://localhost:8100").replace(/\/$/, "");
