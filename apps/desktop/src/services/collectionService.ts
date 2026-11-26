import { API_CONFIG } from '@/constants';
import { apiRequest } from './client';

export interface SourceQuarantineView {
  source: string;
  is_quarantined: boolean;
  reason: string | null;
  failures: number;
}

export interface SourcesQuarantineStatusResponse {
  sources: SourceQuarantineView[];
  jobspy_version: string;
}

export type PatchUpgradeStatus =
  | 'NO_PATCH_AVAILABLE'
  | 'PATCH_VERIFIED'
  | 'PATCH_PROBE_FAILED'
  | 'UPGRADE_FAILED';

export interface PatchUpgradeRequest {
  source?: string | null;
  force_probe?: boolean;
}

export interface PatchUpgradeResponse {
  status: PatchUpgradeStatus | string;
  previous_version: string;
  current_version: string;
  source: string | null;
  quarantine_cleared: boolean;
  units_unquarantined: number;
  message: string;
}

export interface LogEventItem {
  timestamp: string;
  level: string;
  source: string;
  message: string;
}

export interface StartReadinessResponse {
  can_start: boolean;
  total_resumes: number;
  active_batches: number;
  missing_requirements: string[];
  is_bootstrap_complete: boolean;
  scheduler_active: boolean;
}

export interface SchedulerControlResponse {
  active: boolean;
  current_action: string;
  next_slot: string | null;
  wait_seconds: number;
  message: string;
}

export const collectionService = {
  async getSourcesStatus(): Promise<SourcesQuarantineStatusResponse> {
    return apiRequest<SourcesQuarantineStatusResponse>('/collect/sources/status');
  },

  async upgradeAndVerifySources(payload: PatchUpgradeRequest = {}): Promise<PatchUpgradeResponse> {
    return apiRequest<PatchUpgradeResponse>('/collect/sources/upgrade-and-verify', {
      method: 'POST',
      body: JSON.stringify({
        source: payload.source ?? null,
        force_probe: payload.force_probe ?? false,
      }),
      timeout: 120000,
    });
  },

  async getRecentLogs(limit = 25, source?: string): Promise<LogEventItem[]> {
    const params = new URLSearchParams({ limit: String(limit) });
    if (source) params.set('source', source);
    return apiRequest<LogEventItem[]>(`/logs?${params.toString()}`);
  },

  getLogStreamUrl(): string {
    return `${API_CONFIG.baseUrl}/logs/stream`;
  },

  async getSystemReadiness(): Promise<StartReadinessResponse> {
    return apiRequest<StartReadinessResponse>('/system/readiness');
  },

  async getSchedulerStatus(): Promise<SchedulerControlResponse> {
    return apiRequest<SchedulerControlResponse>('/scheduler/status');
  },

  async startScheduler(): Promise<SchedulerControlResponse> {
    return apiRequest<SchedulerControlResponse>('/scheduler/start', {
      method: 'POST',
    });
  },

  async stopScheduler(): Promise<SchedulerControlResponse> {
    return apiRequest<SchedulerControlResponse>('/scheduler/stop', {
      method: 'POST',
    });
  },
};
