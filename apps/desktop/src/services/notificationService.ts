import { apiRequest } from './client';
import type { AppNotification, AppNotificationType } from '@/context/NotificationContext';

interface NotificationApiItem {
  id: string;
  title: string;
  message: string;
  type: AppNotificationType | string;
  timestamp: string;
  read: boolean;
  action_route?: string | null;
}

interface NotificationsListApiResponse {
  notifications: NotificationApiItem[];
  unread_count: number;
  retention_days: number;
}

export interface CodeRedStatus {
  active: boolean;
  sources: string[];
  title: string;
  message: string;
  triggered_at: string | null;
  acknowledged_at: string | null;
}

const VALID_TYPES = new Set<AppNotificationType>([
  'crawl',
  'match',
  'sync',
  'system',
  'warning',
  'error',
]);

function mapApiNotification(item: NotificationApiItem): AppNotification {
  const normalizedType = VALID_TYPES.has(item.type as AppNotificationType)
    ? (item.type as AppNotificationType)
    : 'system';
  return {
    id: item.id,
    title: item.title,
    message: item.message,
    timestamp: item.timestamp,
    read: Boolean(item.read),
    type: normalizedType,
    actionRoute: item.action_route ?? undefined,
  };
}

export const notificationService = {
  async listNotifications(
    limit = 50
  ): Promise<{ notifications: AppNotification[]; unreadCount: number; retentionDays: number }> {
    const params = new URLSearchParams({ limit: String(limit) });
    const res = await apiRequest<NotificationsListApiResponse>(
      `/notifications?${params.toString()}`
    );
    return {
      notifications: (res.notifications || []).map(mapApiNotification),
      unreadCount: res.unread_count ?? 0,
      retentionDays: res.retention_days ?? 7,
    };
  },

  async markAsRead(id: string): Promise<void> {
    await apiRequest<{ ok: boolean }>(`/notifications/${encodeURIComponent(id)}/read`, {
      method: 'POST',
    });
  },

  async markAllRead(): Promise<void> {
    await apiRequest<{ updated: number }>('/notifications/read-all', {
      method: 'POST',
    });
  },

  async deleteNotification(id: string): Promise<void> {
    await apiRequest<{ ok: boolean }>(`/notifications/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
  },

  async clearAllNotifications(): Promise<void> {
    await apiRequest<{ deleted: number }>('/notifications', {
      method: 'DELETE',
    });
  },

  async getCodeRedStatus(): Promise<CodeRedStatus> {
    return apiRequest<CodeRedStatus>('/system/code-red');
  },

  async triggerTestCodeRed(): Promise<CodeRedStatus> {
    return apiRequest<CodeRedStatus>('/system/code-red/test', {
      method: 'POST',
    });
  },

  async acknowledgeCodeRed(): Promise<CodeRedStatus> {
    return apiRequest<CodeRedStatus>('/system/code-red/acknowledge', {
      method: 'POST',
    });
  },

  async stopAndAcknowledgeCodeRed(): Promise<CodeRedStatus> {
    return apiRequest<CodeRedStatus>('/system/code-red/stop', {
      method: 'POST',
    });
  },
};
