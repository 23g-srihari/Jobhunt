import { createContext, useContext, useState, useEffect, useCallback, ReactNode } from 'react';
import { authService } from '@/services/authService';
import { ApiError } from '@/services/client';

interface AuthContextType {
  isUnlocked: boolean;
  isConfigured: boolean | null;
  isLoading: boolean;
  isRetrying: boolean;
  connectionError: string | null;
  unlock: () => void;
  lock: () => void;
  refreshStatus: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

const SESSION_STORAGE_KEY = 'jobhunt_session_unlocked';
const BOOT_MAX_RETRIES = 3;
const BOOT_RETRY_DELAY_MS = 750;

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function formatConnectionError(err: unknown): string {
  if (err instanceof ApiError && err.status >= 500) {
    return `Engine returned an error (HTTP ${err.status}): ${err.message}`;
  }
  return 'Cannot reach the local JobHunt engine. Wait a moment for startup or ensure the backend is running.';
}

export const AuthProvider = ({ children }: { children: ReactNode }) => {
  const [isUnlocked, setIsUnlocked] = useState<boolean>(() => {
    return sessionStorage.getItem(SESSION_STORAGE_KEY) === 'true';
  });
  const [isConfigured, setIsConfigured] = useState<boolean | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isRetrying, setIsRetrying] = useState<boolean>(false);
  const [connectionError, setConnectionError] = useState<string | null>(null);

  const queryPinStatus = useCallback(async (maxRetries: number, cancelledRef?: { current: boolean }) => {
    let lastErr: unknown = null;
    for (let attempt = 0; attempt <= maxRetries; attempt++) {
      if (cancelledRef?.current) return;
      try {
        const res = await authService.getPinStatus();
        if (cancelledRef?.current) return;
        setIsConfigured(res.is_configured);
        setConnectionError(null);
        return;
      } catch (err) {
        lastErr = err;
        const isTransient = !(err instanceof ApiError) || err.status === 0 || err.status >= 500;
        if (!isTransient || attempt === maxRetries) {
          break;
        }
        await sleep(BOOT_RETRY_DELAY_MS);
      }
    }
    if (cancelledRef?.current) return;
    console.error('Failed to query PIN configuration status:', lastErr);
    setConnectionError(formatConnectionError(lastErr));
  }, []);

  const refreshStatus = useCallback(async () => {
    setIsRetrying(true);
    try {
      await queryPinStatus(0);
    } finally {
      setIsRetrying(false);
      setIsLoading(false);
    }
  }, [queryPinStatus]);

  useEffect(() => {
    const cancelledRef = { current: false };
    const boot = async () => {
      await queryPinStatus(BOOT_MAX_RETRIES, cancelledRef);
      if (!cancelledRef.current) {
        setIsLoading(false);
      }
    };
    void boot();
    return () => {
      cancelledRef.current = true;
    };
  }, [queryPinStatus]);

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
        isRetrying,
        connectionError,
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
