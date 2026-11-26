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
};
