import { createContext, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { subscribeUserToPush } from "@/lib/push";

const AuthContext = createContext(null);

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(() => {
    try {
      const token = localStorage.getItem("tcl_token");
      const raw = localStorage.getItem("tcl_user");
      return token && raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  });
  const [loading, setLoading] = useState(() => {
    try {
      const token = localStorage.getItem("tcl_token");
      const raw = localStorage.getItem("tcl_user");
      return Boolean(token && !raw);
    } catch {
      return true;
    }
  });

  useEffect(() => {
    const boot = async () => {
      const token = localStorage.getItem("tcl_token");
      if (!token) {
        localStorage.removeItem("tcl_user");
        setUser(null);
        setLoading(false);
        return;
      }
      try {
        const { data } = await api.get("/auth/me");
        setUser(data);
        try {
          localStorage.setItem("tcl_user", JSON.stringify(data));
        } catch {}
        if ('Notification' in window && Notification.permission === 'granted') {
           subscribeUserToPush();
        }
      } catch {
        localStorage.removeItem("tcl_token");
        localStorage.removeItem("tcl_user");
        setUser(null);
      } finally {
        setLoading(false);
      }
    };
    boot();
  }, []);

  const login = async (email, password) => {
    const { data } = await api.post("/auth/login", { email, password });
    localStorage.setItem("tcl_token", data.token);
    try {
      localStorage.setItem("tcl_user", JSON.stringify(data.user));
    } catch {}
    setUser(data.user);
    if ('Notification' in window) {
      if (Notification.permission === 'default') {
        await Notification.requestPermission();
      }
      if (Notification.permission === 'granted') {
        subscribeUserToPush();
      }
    }
    return data.user;
  };

  const logout = async () => {
    try { await api.post("/auth/logout"); } catch {}
    localStorage.removeItem("tcl_token");
    localStorage.removeItem("tcl_user");
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, setUser }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => useContext(AuthContext);
