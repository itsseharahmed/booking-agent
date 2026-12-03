import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";

type RegistrationDetails = {
  first_name: string;
  last_name: string;
  email: string;
  password: string;
};

type AuthContextValue = {
  token: string | null;
  login: (email: string, password: string) => Promise<void>;
  register: (details: RegistrationDetails) => Promise<void>;
  logout: () => void;
  authenticatedFetch: (input: string, init?: RequestInit) => Promise<Response>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

function getTokenExpiry(token: string): number | null {
  try {
    const payload = token.split(".")[1];
    if (!payload) return null;

    const normalized = payload.replace(/-/g, "+").replace(/_/g, "/");
    const decoded = JSON.parse(
      atob(normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=")),
    ) as { exp?: unknown };

    return typeof decoded.exp === "number" ? decoded.exp * 1000 : null;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(null);

  const logout = useCallback(() => {
    setToken(null);
  }, []);

  useEffect(() => {
    if (!token) return;

    const expiresAt = getTokenExpiry(token);
    if (expiresAt === null) return;

    const remaining = expiresAt - Date.now();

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
    const response = await fetch("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });

    if (!response.ok) {
      throw new Error(
        response.status === 401
          ? "Invalid email or password."
          : "Unable to sign in. Please try again.",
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

  async function register(details: RegistrationDetails) {
    const response = await fetch("/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(details),
    });

    if (!response.ok) {
      if (response.status === 409) {
        throw new Error("An account with this email already exists.");
      }

      if (response.status === 422) {
        throw new Error("Please check your registration details.");
      }

      throw new Error("Unable to create your account.");
    }

    //registration does not return a JWT; log in explicitly
    await login(details.email, details.password);
  }

  const authenticatedFetch = useCallback(
    async (input: string, init: RequestInit = {}): Promise<Response> => {
      if (!token) {
        throw new Error("Your session has expired. Please sign in.");
      }

      const headers = new Headers(init.headers);
      headers.set("Authorization", `Bearer ${token}`);

      const response = await fetch(input, {
        ...init,
        headers,
      });

      if (response.status === 401) {
        logout();
        throw new Error("Your session has expired. Please sign in again.");
      }

      return response;
    },
    [token, logout],
  );

  return (
    <AuthContext.Provider
      value={{ token, login, register, logout, authenticatedFetch }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);

  if (!context) {
    throw new Error("useAuth must be used within AuthProvider");
  }

  return context;
}
