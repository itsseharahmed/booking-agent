import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";

type AdminAuthValue = {
  token: string | null;
  //true until the refresh cookie has been checked on first load
  initializing: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  adminFetch: (path: string, init?: RequestInit) => Promise<Response>;
};

const AdminAuthContext = createContext<AdminAuthValue | null>(null);

// renew this long before the access token expires so a request that is
// already in flight is not rejected mid-way
const RENEW_MARGIN_MS = 60_000;

function tokenExpiry(token: string): number | null {
  try {
    const encoded = token.split(".")[1];
    if (!encoded) return null;

    const normalized = encoded.replace(/-/g, "+").replace(/_/g, "/");
    const payload = JSON.parse(
      atob(normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=")),
    ) as { exp?: unknown };

    return typeof payload.exp === "number" ? payload.exp * 1000 : null;
  } catch {
    return null;
  }
}

function readAccessToken(data: unknown): string {
  if (
    typeof data !== "object" ||
    data === null ||
    !("access_token" in data) ||
    typeof data.access_token !== "string"
  ) {
    throw new Error("Invalid authentication response.");
  }

  return data.access_token;
}

export function AdminAuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [initializing, setInitializing] = useState(true);

  // asks the server for a fresh access token using the admin refresh
  // cookie. Returns null when there is no usable admin session.
  const renewToken = useCallback(async (): Promise<string | null> => {
    try {
      const response = await fetch("/admin/auth/refresh", {
        method: "POST",
        credentials: "include",
      });

      if (!response.ok) {
        setToken(null);
        return null;
      }

      const renewed = readAccessToken(await response.json());

      setToken(renewed);
      return renewed;
    } catch {
      setToken(null);
      return null;
    }
  }, []);

  // restore the session on first load so a reload no longer signs out
  useEffect(() => {
    let active = true;

    async function restore() {
      await renewToken();

      if (active) setInitializing(false);
    }

    void restore();

    return () => {
      active = false;
    };
  }, [renewToken]);

  const logout = useCallback(() => {
    setToken(null);

    // clearing the cookie is not awaited: the caller usually navigates
    // away immediately, and the request completes regardless
    void fetch("/admin/auth/logout", {
      method: "POST",
      credentials: "include",
    }).catch(() => undefined);
  }, []);

  // renew shortly before expiry instead of signing the admin out
  useEffect(() => {
    if (!token) return;

    const expiresAt = tokenExpiry(token);
    if (expiresAt === null) return;

    const remaining = expiresAt - Date.now() - RENEW_MARGIN_MS;

    if (remaining <= 0) {
      void renewToken();
      return;
    }

    const timeout = window.setTimeout(
      () => {
        void renewToken();
      },
      Math.min(remaining, 2_147_483_647),
    );

    return () => window.clearTimeout(timeout);
  }, [token, renewToken]);

  async function login(email: string, password: string) {
    const response = await fetch("/admin/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      //needed for the server to set the refresh cookie
      credentials: "include",
      body: JSON.stringify({ email, password }),
    });

    if (!response.ok) {
      throw new Error(
        response.status === 401
          ? "Invalid email or password."
          : "Unable to sign in. Please try again.",
      );
    }

    setToken(readAccessToken(await response.json()));
  }

  const adminFetch = useCallback(
    async (path: string, init: RequestInit = {}): Promise<Response> => {
      if (!token) {
        throw new Error("Your session has expired. Please sign in.");
      }

      const headers = new Headers(init.headers);
      headers.set("Authorization", `Bearer ${token}`);

      const response = await fetch(path, { ...init, headers });

      if (response.status !== 401) {
        return response;
      }

      // one retry with a renewed token, so an access token that expired
      // between render and request does not surface as a sign-out
      const renewed = await renewToken();

      if (renewed === null) {
        throw new Error("Your session has expired. Please sign in again.");
      }

      const retryHeaders = new Headers(init.headers);
      retryHeaders.set("Authorization", `Bearer ${renewed}`);

      const retried = await fetch(path, { ...init, headers: retryHeaders });

      if (retried.status === 401) {
        setToken(null);
        throw new Error("Your session has expired. Please sign in again.");
      }

      return retried;
    },
    [token, renewToken],
  );

  return (
    <AdminAuthContext.Provider
      value={{ token, initializing, login, logout, adminFetch }}
    >
      {children}
    </AdminAuthContext.Provider>
  );
}

export function useAdminAuth(): AdminAuthValue {
  const context = useContext(AdminAuthContext);

  if (!context) {
    throw new Error("useAdminAuth must be used within AdminAuthProvider");
  }

  return context;
}
