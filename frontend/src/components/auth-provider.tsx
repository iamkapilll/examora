"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import type { ReactNode } from "react";

import { ApiError, apiRequest, type User } from "@/lib/api";

type AuthContextValue = {
  user: User | null;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<User>;
  signOut: () => Promise<void>;
  retry: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    const currentUser = await apiRequest<User>("/api/v1/auth/me");
    setUser(currentUser);
    setError(null);
    setLoading(false);
    return currentUser;
  }, []);

  const retry = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      await refresh();
    } catch (requestError) {
      if (requestError instanceof ApiError && requestError.status === 401) {
        setUser(null);
        setLoading(false);
        return;
      }
      setLoading(false);
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Account information could not be loaded.",
      );
    }
  }, [refresh]);

  useEffect(() => {
    let active = true;
    apiRequest<User>("/api/v1/auth/me")
      .then((currentUser) => {
        if (active) {
          setUser(currentUser);
          setError(null);
        }
      })
      .catch((requestError: unknown) => {
        if (!active) return;
        if (requestError instanceof ApiError && requestError.status === 401) {
          setUser(null);
          return;
        }
        setError(
          requestError instanceof Error
            ? requestError.message
            : "Account information could not be loaded.",
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const signOut = useCallback(async () => {
    await apiRequest<{ message: string }>("/api/v1/auth/logout", { method: "POST" });
    setUser(null);
  }, []);

  const value = useMemo(
    () => ({ user, loading, error, refresh, signOut, retry }),
    [user, loading, error, refresh, signOut, retry],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider.");
  return context;
}
