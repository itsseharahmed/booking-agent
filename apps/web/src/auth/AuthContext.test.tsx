import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AuthProvider, useAuth } from "./AuthContext";

function TestSession() {
  const { token, initializing, login, logout, authenticatedFetch } = useAuth();

  return (
    <div>
      <span>
        {initializing ? "Restoring" : token ? "Signed in" : "Signed out"}
      </span>

      <button
        onClick={() => void login("patient@example.com", "password123456")}
      >
        Login
      </button>

      <button
        onClick={() =>
          void authenticatedFetch("/agent/chat").catch(() => undefined)
        }
      >
        Check session
      </button>

      <button onClick={logout}>Sign out</button>
    </div>
  );
}

type StubResponse = {
  ok: boolean;
  status: number;
  json?: () => Promise<unknown>;
};

// a path-aware stub, so a call order change does not silently rewire
// which response each request receives
function stubFetch(routes: Record<string, StubResponse | StubResponse[]>) {
  const pending = { ...routes };

  const mock = vi.fn((input: string) => {
    const route = pending[input];

    if (route === undefined) {
      return Promise.reject(new Error(`Unexpected request: ${input}`));
    }

    if (Array.isArray(route)) {
      const next = route.shift();

      if (next === undefined) {
        return Promise.reject(new Error(`Exhausted route: ${input}`));
      }

      return Promise.resolve(next);
    }

    return Promise.resolve(route);
  });

  vi.stubGlobal("fetch", mock);
  return mock;
}

const noSession: StubResponse = {
  ok: false,
  status: 401,
  json: async () => ({}),
};

const loggedIn: StubResponse = {
  ok: true,
  status: 200,
  json: async () => ({ access_token: "test-jwt" }),
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Session handling", () => {
  it("restores a session from the refresh cookie on load", async () => {
    stubFetch({ "/auth/refresh": loggedIn });

    render(
      <AuthProvider>
        <TestSession />
      </AuthProvider>,
    );

    // this is the reload case: no login, the cookie alone signs you in
    expect(await screen.findByText("Signed in")).toBeInTheDocument();
  });

  it("stays signed out when there is no refresh cookie", async () => {
    stubFetch({ "/auth/refresh": noSession });

    render(
      <AuthProvider>
        <TestSession />
      </AuthProvider>,
    );

    expect(await screen.findByText("Signed out")).toBeInTheDocument();
  });

  it("retries a 401 with a renewed token instead of signing out", async () => {
    stubFetch({
      "/auth/refresh": [noSession, loggedIn],
      "/auth/login": loggedIn,
      // first call fails on an expired access token, the retry succeeds
      "/agent/chat": [
        { ok: false, status: 401 },
        { ok: true, status: 200, json: async () => ({}) },
      ],
    });

    render(
      <AuthProvider>
        <TestSession />
      </AuthProvider>,
    );

    await screen.findByText("Signed out");
    fireEvent.click(screen.getByRole("button", { name: "Login" }));
    await waitFor(() => {
      expect(screen.getByText("Signed in")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Check session" }));

    // the point of the retry: a stale access token is not a sign-out
    await waitFor(() => {
      expect(screen.getByText("Signed in")).toBeInTheDocument();
    });
  });

  it("signs out when a 401 survives the renewal attempt", async () => {
    stubFetch({
      "/auth/refresh": [noSession, noSession],
      "/auth/login": loggedIn,
      "/agent/chat": { ok: false, status: 401 },
    });

    render(
      <AuthProvider>
        <TestSession />
      </AuthProvider>,
    );

    await screen.findByText("Signed out");
    fireEvent.click(screen.getByRole("button", { name: "Login" }));
    await waitFor(() => {
      expect(screen.getByText("Signed in")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Check session" }));

    await waitFor(() => {
      expect(screen.getByText("Signed out")).toBeInTheDocument();
    });
  });

  it("asks the server to clear the cookie on sign out", async () => {
    const mock = stubFetch({
      "/auth/refresh": loggedIn,
      "/auth/logout": { ok: true, status: 204 },
    });

    render(
      <AuthProvider>
        <TestSession />
      </AuthProvider>,
    );

    await screen.findByText("Signed in");

    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));

    await waitFor(() => {
      expect(screen.getByText("Signed out")).toBeInTheDocument();
    });

    // without this the cookie would outlive the sign-out
    expect(mock).toHaveBeenCalledWith(
      "/auth/logout",
      expect.objectContaining({ method: "POST", credentials: "include" }),
    );
  });

  it("sends credentials so the refresh cookie is set and returned", async () => {
    const mock = stubFetch({
      "/auth/refresh": noSession,
      "/auth/login": loggedIn,
    });

    render(
      <AuthProvider>
        <TestSession />
      </AuthProvider>,
    );

    await screen.findByText("Signed out");
    fireEvent.click(screen.getByRole("button", { name: "Login" }));

    await waitFor(() => {
      expect(screen.getByText("Signed in")).toBeInTheDocument();
    });

    // a cookie is neither stored nor sent without this
    expect(mock).toHaveBeenCalledWith(
      "/auth/login",
      expect.objectContaining({ credentials: "include" }),
    );
    expect(mock).toHaveBeenCalledWith(
      "/auth/refresh",
      expect.objectContaining({ credentials: "include" }),
    );
  });
});
