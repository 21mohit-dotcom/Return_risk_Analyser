// Who is logged in, shared with every screen through React context.
import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { get, getToken, postForm, setToken, setUnauthorizedHandler } from "../api/client";
import type { Token, User } from "../api/types";

interface AuthState {
  user: User | null;
  /** True while we check a token saved from an earlier visit. */
  restoring: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<User | null>(null);
  const [restoring, setRestoring] = useState(() => getToken() !== null);

  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
    queryClient.clear(); // never show one user's cached data to the next
  }, [queryClient]);

  useEffect(() => {
    setUnauthorizedHandler(logout);
    if (getToken()) {
      get<User>("/auth/me")
        .then(setUser)
        .catch(() => setToken(null))
        .finally(() => setRestoring(false));
    }
  }, [logout]);

  const login = useCallback(async (email: string, password: string) => {
    const token = await postForm<Token>("/auth/login", { username: email, password });
    setToken(token.access_token);
    setUser(await get<User>("/auth/me"));
  }, []);

  const value = useMemo(() => ({ user, restoring, login, logout }), [user, restoring, login, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components -- the hook belongs with its provider
export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
