import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The built UI is served by FastAPI at /ui (see server.py). In development, `npm run dev`
// serves it on :5173 and forwards the API to the Python server on :8000.
export default defineConfig({
  base: "/ui/",
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/auth": "http://127.0.0.1:8000",
    },
  },
  build: { outDir: "dist", emptyOutDir: true },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
    css: false,
  },
});
