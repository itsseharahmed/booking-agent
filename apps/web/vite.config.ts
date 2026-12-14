
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// Vitest runs component tests without opening a browser.
// jsdom simulates the browser environment for React tests.
export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
  server: {
    proxy: {
      "/agent": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/auth": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/appointments": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/clinics": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/optometrists": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/schedules": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/services": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/admin/auth": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/admin/practice-knowledge": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/admin/clinics": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      // the SPA pages are /admin/team and /admin/accept-invite, which
      // neither of these prefixes matches
      "/admin/invites": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/admin/me": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      // the front desk page is /admin/front-desk, which none of these match
      "/admin/patients": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/admin/appointments": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      // the activity page is /admin/activity, which this never matches
      "/admin/audit": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/availability": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
