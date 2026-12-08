import tailwindcss from "@tailwindcss/vite";
import { tanstackStart } from "@tanstack/react-start/plugin/vite";
import viteReact from "@vitejs/plugin-react";
import { nitro } from "nitro/vite";
import { defineConfig } from "vite";

export default defineConfig({
	server: { port: 3100, strictPort: true },
	preview: { port: 3100, strictPort: true },
	resolve: { tsconfigPaths: true },
	plugins: [nitro(), tailwindcss(), tanstackStart(), viteReact()],
});
