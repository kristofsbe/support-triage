import { createStart } from "@tanstack/react-start";

// Data is fetched client-side from the FastAPI backend; the server only renders the HTML shell.
export const startInstance = createStart(() => ({ defaultSsr: false }));
