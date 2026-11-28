import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, hasSession, login as apiLogin, logout as apiLogout, setLogoutHandler } from "./api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(hasSession());

  useEffect(() => {
    setLogoutHandler(() => setUser(null));
    if (hasSession()) {
      api("auth/me/")
        .then(setUser)
        .catch(() => apiLogout())
        .finally(() => setLoading(false));
    }
  }, []);

  const login = useCallback(async (username, password) => {
    await apiLogin(username, password);
    setUser(await api("auth/me/"));
  }, []);

  // The Admin can do everything; other roles only what is listed.
  const can = useCallback(
    (...roles) => Boolean(user && (user.role === "ADMIN" || roles.includes(user.role))),
    [user],
  );

  return (
    <AuthContext.Provider value={{ user, loading, login, logout: apiLogout, can }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
