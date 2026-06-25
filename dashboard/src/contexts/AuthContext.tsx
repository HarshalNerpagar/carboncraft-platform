import { createContext, useContext, useState, useEffect, type ReactNode } from 'react';
import api from '../services/api';

interface Agent {
  id: string;
  email: string;
  name: string;
  phone: string | null;
  avatar_url: string | null;
  role: 'admin' | 'agent' | 'viewer';
  is_active: boolean;
  is_online: boolean;
  conversations_handled: number;
  messages_sent: number;
  avg_response_time_seconds: number;
  last_login: string | null;
  created_at: string;
}

interface AuthContextType {
  agent: Agent | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  isAdmin: boolean;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

// Only store agent info in localStorage for UI state (not security-sensitive)
const AGENT_KEY = 'carboncraft_agent';

export function AuthProvider({ children }: { children: ReactNode }) {
  const [agent, setAgent] = useState<Agent | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  // Listen for auth:expired events dispatched by the API interceptor or WebSocket
  // When a 401 is received on a non-auth endpoint, clear React state so
  // ProtectedRoute redirects to login
  useEffect(() => {
    const handleExpiry = () => {
      setAgent(null);
      localStorage.removeItem(AGENT_KEY);
    };
    window.addEventListener('auth:expired', handleExpiry);
    return () => window.removeEventListener('auth:expired', handleExpiry);
  }, []);

  // Initialize auth state by checking with server
  useEffect(() => {
    const initAuth = async () => {
      // Try to restore agent from localStorage for immediate UI
      const storedAgent = localStorage.getItem(AGENT_KEY);
      if (storedAgent) {
        try {
          setAgent(JSON.parse(storedAgent));
        } catch {
          localStorage.removeItem(AGENT_KEY);
        }
      }

      // Verify with server using HTTP-only cookie
      try {
        const { data } = await api.post('/auth/refresh');
        setAgent(data.agent);
        localStorage.setItem(AGENT_KEY, JSON.stringify(data.agent));
      } catch {
        // Token invalid or expired - clear state
        setAgent(null);
        localStorage.removeItem(AGENT_KEY);
      } finally {
        setIsLoading(false);
      }
    };

    initAuth();
  }, []);

  // Proactively roll the token forward well before its 24h expiry, so a long agent
  // shift never hits a hard expiry mid-work. (On-demand refresh in the API
  // interceptor / WebSocket still covers edge cases; this just reduces how often
  // those fire.)
  useEffect(() => {
    if (!agent) return;
    const REFRESH_INTERVAL_MS = 12 * 60 * 60 * 1000; // 12h
    const id = setInterval(() => {
      api.post('/auth/refresh').catch(() => {
        // A genuine failure is handled by the interceptor / next request; ignore.
      });
    }, REFRESH_INTERVAL_MS);
    return () => clearInterval(id);
  }, [agent]);

  const login = async (email: string, password: string) => {
    try {
      const { data } = await api.post('/auth/login', { email, password });

      const { agent: agentData } = data;

      // Store agent in state and localStorage (for UI state only)
      setAgent(agentData);
      localStorage.setItem(AGENT_KEY, JSON.stringify(agentData));

      // Note: Token is now stored in HTTP-only cookie by the server
      // No need to set Authorization header - cookie is sent automatically
    } catch (error: any) {
      const message = error.response?.data?.detail || 'Login failed';
      throw new Error(message);
    }
  };

  const logout = async () => {
    try {
      await api.post('/auth/logout');
    } catch {
      // Ignore logout errors
    } finally {
      // Clear state
      setAgent(null);

      // Clear localStorage
      localStorage.removeItem(AGENT_KEY);

      // Note: Cookie is cleared by the server
    }
  };

  const value: AuthContextType = {
    agent,
    isAuthenticated: !!agent,
    isLoading,
    login,
    logout,
    isAdmin: agent?.role === 'admin',
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
