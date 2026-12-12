import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev mode only: forward /api calls to the backend. If your backend runs on another
// port, start Vite with e.g.  $env:BACKEND_PORT=8001; npx vite
// (Simplest: use start.bat, which serves the app and API together on one port.)
const backendPort = process.env.BACKEND_PORT || 8000;

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": `http://127.0.0.1:${backendPort}` },
  },
});
