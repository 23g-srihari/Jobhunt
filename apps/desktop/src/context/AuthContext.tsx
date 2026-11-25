import { createContext, useContext, useState, useEffect, useCallback, ReactNode } from 'react';
import { authService } from '@/services/authService';

interface AuthContextType {
  isUnlocked: boolean;
  isConfigured: boolean | null;
  isLoading: boolean;
  unlock: () => void;
  lock: () => void;
  refreshStatus: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

const SESSION_STORAGE_KEY = 'jobhunt_session_unlocked';

export const AuthProvider = ({ children }: { children: ReactNode }) => {
  const [isUnlocked, setIsUnlocked] = useState<boolean>(() => {
    return sessionStorage.getItem(SESSION_STORAGE_KEY) === 'true';
  });
  const [isConfigured, setIsConfigured] = useState<boolean | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  const refreshStatus = useCallback(async () => {
    try {
      const res = await authService.getPinStatus();
      setIsConfigured(res.is_configured);
    } catch (err) {
      console.error('Failed to query PIN configuration status:', err);
      // In case backend is unreachable or local dev, fallback safely
      setIsConfigured(false);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshStatus();
  }, [refreshStatus]);

  const unlock = useCallback(() => {
    sessionStorage.setItem(SESSION_STORAGE_KEY, 'true');
    setIsUnlocked(true);
  }, []);

  const lock = useCallback(() => {
    sessionStorage.removeItem(SESSION_STORAGE_KEY);
    setIsUnlocked(false);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        isUnlocked,
        isConfigured,
        isLoading,
        unlock,
        lock,
        refreshStatus,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextType {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
