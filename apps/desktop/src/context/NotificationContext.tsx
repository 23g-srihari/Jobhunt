import { createContext, useCallback, useContext, useEffect, useRef, useState, ReactNode } from 'react';
import { AlertColor } from '@mui/material';
import NotificationSnackbar from '@/components/common/NotificationSnackbar';
import { useAuth } from '@/context/AuthContext';
import { collectionService, LogEventItem } from '@/services/collectionService';
import { CodeRedStatus, notificationService } from '@/services/notificationService';

export type AppNotificationType = 'crawl' | 'match' | 'sync' | 'system' | 'warning' | 'error';

export interface AppNotification {
  id: string;
  title: string;
  message: string;
  timestamp: string;
  read: boolean;
  type: AppNotificationType;
  actionRoute?: string;
}

export interface AddNotificationInput {
  id?: string;
  title: string;
  message: string;
  type?: AppNotificationType;
  timestamp?: string;
  actionRoute?: string;
}

interface NotificationContextType {
  notifications: AppNotification[];
  unreadCount: number;
  codeRed: CodeRedStatus;
  isCodeRedSubmitting: boolean;
  addNotification: (input: AddNotificationInput) => void;
  refreshNotifications: () => Promise<void>;
  refreshCodeRed: () => Promise<void>;
  triggerTestCodeRed: () => Promise<void>;
  acknowledgeCodeRed: () => Promise<void>;
  stopAndAcknowledgeCodeRed: () => Promise<void>;
  markAsRead: (id: string) => void;
  markAllRead: () => void;
  deleteNotification: (id: string) => void;
  clearAllNotifications: () => void;
  showNotification: (message: string, severity?: AlertColor) => void;
  hideNotification: () => void;
}

const MAX_NOTIFICATIONS = 50;

const DEFAULT_CODE_RED: CodeRedStatus = {
  active: false,
  sources: [],
  title: '',
  message: '',
  triggered_at: null,
  acknowledged_at: null,
};

const NotificationContext = createContext<NotificationContextType | undefined>(undefined);

function mapTypeToSeverity(type: AppNotificationType): AlertColor {
  if (type === 'error') return 'error';
  if (type === 'warning') return 'warning';
  if (type === 'crawl') return 'success';
  return 'info';
}

export function NotificationProvider({ children }: { children: ReactNode }) {
  const { isUnlocked } = useAuth();
  const [notifications, setNotifications] = useState<AppNotification[]>([]);
  const [codeRed, setCodeRed] = useState<CodeRedStatus>(DEFAULT_CODE_RED);
  const [isCodeRedSubmitting, setIsCodeRedSubmitting] = useState(false);
  const [toastOpen, setToastOpen] = useState(false);
  const [toastMessage, setToastMessage] = useState('');
  const [toastSeverity, setToastSeverity] = useState<AlertColor>('info');

  const knownIdsRef = useRef<Set<string>>(new Set());
  const initializedRef = useRef(false);
  const pypiCheckedRef = useRef(false);
  const sseRefreshTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const showNotification = useCallback((message: string, severity: AlertColor = 'info') => {
    setToastMessage(message);
    setToastSeverity(severity);
    setToastOpen(true);
  }, []);

  const hideNotification = useCallback(() => {
    setToastOpen(false);
  }, []);

  const refreshCodeRed = useCallback(async () => {
    if (!isUnlocked) return;
    try {
      const status = await notificationService.getCodeRedStatus();
      setCodeRed(status);
    } catch {
      // Preserve last known Code Red state across transient errors
    }
  }, [isUnlocked]);

  const triggerTestCodeRed = useCallback(async () => {
    setIsCodeRedSubmitting(true);
    try {
      const updated = await notificationService.triggerTestCodeRed();
      setCodeRed(updated);
      showNotification('Simulated Code Red alarm triggered.', 'warning');
    } catch {
      showNotification('Could not trigger test Code Red alarm.', 'error');
    } finally {
      setIsCodeRedSubmitting(false);
    }
  }, [showNotification]);

  const acknowledgeCodeRed = useCallback(async () => {
    setIsCodeRedSubmitting(true);
    try {
      const updated = await notificationService.acknowledgeCodeRed();
      setCodeRed(updated);
      showNotification('Code Red alert cleared.', 'info');
    } catch {
      showNotification('Could not clear Code Red alert.', 'error');
    } finally {
      setIsCodeRedSubmitting(false);
    }
  }, [showNotification]);

  const stopAndAcknowledgeCodeRed = useCallback(async () => {
    setIsCodeRedSubmitting(true);
    try {
      const updated = await notificationService.stopAndAcknowledgeCodeRed();
      setCodeRed(updated);
      showNotification('Scraper stopped and Code Red alert cleared.', 'success');
    } catch {
      showNotification('Failed to stop scraper and clear Code Red.', 'error');
    } finally {
      setIsCodeRedSubmitting(false);
    }
  }, [showNotification]);

  const refreshNotifications = useCallback(async () => {
    if (!isUnlocked) return;
    try {
      const res = await notificationService.listNotifications(MAX_NOTIFICATIONS);
      const items = res.notifications;
      if (initializedRef.current) {
        const newestUnread = items.find((item) => !item.read && !knownIdsRef.current.has(item.id));
        if (newestUnread) {
          showNotification(
            `${newestUnread.title}: ${newestUnread.message}`,
            mapTypeToSeverity(newestUnread.type)
          );
        }
      }
      knownIdsRef.current = new Set(items.map((item) => item.id));
      initializedRef.current = true;
      setNotifications(items);
    } catch {
      // Preserve last fetched notifications across transient errors
    }
  }, [isUnlocked, showNotification]);

  useEffect(() => {
    if (!isUnlocked) {
      initializedRef.current = false;
      pypiCheckedRef.current = false;
      knownIdsRef.current = new Set();
      setNotifications([]);
      setCodeRed(DEFAULT_CODE_RED);
      return undefined;
    }

    void refreshNotifications();
    void refreshCodeRed();
    if (!pypiCheckedRef.current) {
      pypiCheckedRef.current = true;
      void collectionService
        .checkSourcesUpdate()
        .then((res) => {
          if (res.notified) {
            return refreshNotifications();
          }
          return undefined;
        })
        .catch(() => {
          // Offline / PyPI unreachable fails open quietly
        });
    }

    const eventSource = new EventSource(collectionService.getLogStreamUrl());
    eventSource.onmessage = (event) => {
      try {
        const parsed = JSON.parse(event.data) as LogEventItem;
        if (!parsed || !parsed.source) return;
        const src = parsed.source.toUpperCase();
        const lvl = (parsed.level || '').toUpperCase();

        if (src === 'CODE_RED') {
          void refreshCodeRed();
        }

        const isNotificationEvent =
          src === 'NOTIFICATION' ||
          src === 'CODE_RED' ||
          src === 'ORCHESTRATOR' ||
          src === 'SCHEDULER' ||
          src === 'COLLECTOR' ||
          lvl === 'ERROR';
        if (!isNotificationEvent) return;

        if (sseRefreshTimerRef.current) {
          clearTimeout(sseRefreshTimerRef.current);
        }
        sseRefreshTimerRef.current = setTimeout(
          () => {
            void refreshNotifications();
            void refreshCodeRed();
          },
          src === 'NOTIFICATION' || src === 'CODE_RED' ? 120 : 450
        );
      } catch {
        // Ignore keep-alive or malformed SSE frames
      }
    };

    return () => {
      if (sseRefreshTimerRef.current) {
        clearTimeout(sseRefreshTimerRef.current);
      }
      eventSource.close();
    };
  }, [isUnlocked, refreshNotifications, refreshCodeRed]);

  const addNotification = useCallback((input: AddNotificationInput) => {
    const nextItem: AppNotification = {
      id: input.id || `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      title: input.title,
      message: input.message,
      timestamp: input.timestamp || new Date().toISOString(),
      read: false,
      type: input.type ?? 'system',
      actionRoute: input.actionRoute,
    };
    knownIdsRef.current.add(nextItem.id);
    setNotifications((prev) => {
      const deduped = prev.filter((item) => item.id !== nextItem.id);
      return [nextItem, ...deduped].slice(0, MAX_NOTIFICATIONS);
    });
  }, []);

  const markAsRead = useCallback((id: string) => {
    setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, read: true } : n)));
    void notificationService.markAsRead(id).catch(() => {
      void refreshNotifications();
    });
  }, [refreshNotifications]);

  const markAllRead = useCallback(() => {
    setNotifications((prev) => prev.map((n) => ({ ...n, read: true })));
    void notificationService.markAllRead().catch(() => {
      void refreshNotifications();
    });
  }, [refreshNotifications]);

  const deleteNotification = useCallback((id: string) => {
    setNotifications((prev) => prev.filter((n) => n.id !== id));
    void notificationService.deleteNotification(id).catch(() => {
      void refreshNotifications();
    });
  }, [refreshNotifications]);

  const clearAllNotifications = useCallback(() => {
    setNotifications([]);
    void notificationService.clearAllNotifications().catch(() => {
      void refreshNotifications();
    });
  }, [refreshNotifications]);

  const unreadCount = notifications.filter((n) => !n.read).length;

  return (
    <NotificationContext.Provider
      value={{
        notifications,
        unreadCount,
        codeRed,
        isCodeRedSubmitting,
        addNotification,
        refreshNotifications,
        refreshCodeRed,
        triggerTestCodeRed,
        acknowledgeCodeRed,
        stopAndAcknowledgeCodeRed,
        markAsRead,
        markAllRead,
        deleteNotification,
        clearAllNotifications,
        showNotification,
        hideNotification,
      }}
    >
      {children}
      <NotificationSnackbar
        open={toastOpen}
        message={toastMessage}
        severity={toastSeverity}
        onClose={hideNotification}
      />
    </NotificationContext.Provider>
  );
}

export function useNotifications(): NotificationContextType {
  const context = useContext(NotificationContext);
  if (!context) {
    throw new Error('useNotifications must be used within a NotificationProvider');
  }
  return context;
}
