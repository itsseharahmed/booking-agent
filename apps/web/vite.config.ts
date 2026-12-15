import type { IncomingMessage } from "node:http";

import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

const API = "http://127.0.0.1:8000";

// Some app pages share their path with an API route (/appointments,
// /clinics). Refreshing such a page is a browser navigation, which asks
// for HTML; send that to the app instead of the API. The app's own
// requests are fetch() calls, which never ask for HTML.
function servePageOnNavigation(request: IncomingMessage) {
  if (request.headers.accept?.includes("text/html")) {
    return "/index.html";
  }

  return undefined;
}

// every API prefix is forwarded to the backend the same way
const api = {
  target: API,
  changeOrigin: true,
  bypass: servePageOnNavigation,
};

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
      "/agent": api,
      "/auth": api,
      "/appointments": api,
      "/clinics": api,
      "/optometrists": api,
      "/schedules": api,
      "/services": api,
      "/admin/auth": api,
      "/admin/practice-knowledge": api,
      "/admin/clinics": api,
      // the SPA pages are /admin/team and /admin/accept-invite, which
      // neither of these prefixes matches
      "/admin/invites": api,
      "/admin/me": api,
      // the front desk page is /admin/front-desk, which none of these match
      "/admin/patients": api,
      "/admin/appointments": api,
      // the activity page is /admin/activity, which this never matches
      "/admin/audit": api,
      "/availability": api,
    },
  },
});