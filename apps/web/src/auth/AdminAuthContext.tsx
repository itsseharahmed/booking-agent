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
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  adminFetch: (path: string, init?: RequestInit) => Promise<Response>;
};

const AdminAuthContext = createContext<AdminAuthValue | null>(null);

function tokenExpiry(token: string): number | null {
  try {
    const encoded = token.split(".")[1];
    if (!encoded) return null;

    const normalized = encoded.replace(/-/g, "+").replace(/_/g, "/");
    const payload = JSON.parse(
      atob(normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=")),
    ) as { exp?: unknown };

    return typeof payload.exp === "number"
      ? payload.exp * 1000
      : null;
  } catch {
    return null;
  }
}

export function AdminAuthProvider({
  children,
}: {
  children: ReactNode;
}) {
  const [token, setToken] = useState<string | null>(null);

  const logout = useCallback(() => setToken(null), []);

  useEffect(() => {
    if (!token) return;

    const expiry = tokenExpiry(token);
    if (expiry === null) return;

    const remaining = expiry - Date.now();

    if (remaining <= 0) {
      logout();
      return;
    }

    const timeout = window.setTimeout(
      logout,
      Math.min(remaining, 2_147_483_647),
    );

    return () => window.clearTimeout(timeout);
  }, [token, logout]);

  async function login(email: string, password: string) {
    const response = await fetch("/admin/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });

    if (!response.ok) {
      throw new Error(
        response.status === 401
          ? "Invalid administrator credentials."
          : "Unable to sign in as administrator.",
      );
    }

    const data: unknown = await response.json();

    if (
      typeof data !== "object" ||
      data === null ||
      !("access_token" in data) ||
      typeof data.access_token !== "string"
    ) {
      throw new Error("Invalid authentication response.");
    }

    setToken(data.access_token);
  }

  const adminFetch = useCallback(
    async (path: string, init: RequestInit = {}) => {
      if (!token) {
        throw new Error("Administrator session required.");
      }

      const headers = new Headers(init.headers);
      headers.set("Authorization", `Bearer ${token}`);

      const response = await fetch(path, {
        ...init,
        headers,
      });

      if (response.status === 401 || response.status === 403) {
        logout();
        throw new Error(
          "Administrator authentication failed. Please sign in again.",
        );
      }

      return response;
    },
    [token, logout],
  );

  return (
    <AdminAuthContext.Provider
      value={{ token, login, logout, adminFetch }}
    >
      {children}
    </AdminAuthContext.Provider>
  );
}

export function useAdminAuth() {
  const context = useContext(AdminAuthContext);

  if (!context) {
    throw new Error(
      "useAdminAuth must be used within AdminAuthProvider",
    );
  }

  return context;
}