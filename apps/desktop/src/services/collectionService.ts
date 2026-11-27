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

export interface JobSpyUpdateCheckResponse {
  installed_version: string;
  latest_version: string | null;
  update_available: boolean;
  checked: boolean;
  notified: boolean;
  message: string;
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

export interface HuntTopHit {
  job_id: string;
  title: string;
  company: string;
  url: string;
  match_score: number;
}

export interface HuntRejection {
  job_id: string;
  title: string;
  company: string;
  reason: string;
  status: 'DISCARDED' | 'FAILED' | string;
}

export interface HuntPlatformBreakdown {
  name: string;
  source: string;
  directive: string;
  yield: number;
  qualified: number;
  top_hits: HuntTopHit[];
  rejections: HuntRejection[];
}

export interface HuntSession {
  id: string;
  start_time: string;
  status: 'COMPLETED' | 'ACTIVE' | 'HALTED' | string;
  mode: 'AUTONOMOUS' | 'TACTICAL' | string;
  jobs_scanned: number;
  jobs_enriched: number;
  jobs_classified: number;
  matches_found: number;
  location: string;
  platforms: HuntPlatformBreakdown[];
}

export interface HuntActivityItem {
  id: string;
  timestamp: string;
  level: string;
  source: string;
  message: string;
}

export interface HuntStorageStats {
  db_size_bytes: number;
  raw_jobs_count: number;
  approved_jobs_count: number;
  logs_count: number;
  retention_days: number;
}

export interface HuntPurgeResult {
  purged_jobs: number;
  purged_logs: number;
  db_size_bytes_before: number;
  db_size_bytes_after: number;
  retention_days: number;
}

export type PipelinePhase = 'IDLE' | 'CRAWLING' | 'ENRICHING' | 'AI_MATCHING' | string;
export type PipelineMode = 'NONE' | 'BOOTSTRAP' | 'INCREMENTAL' | 'MANUAL' | string;

export interface StartReadinessResponse {
  can_start: boolean;
  total_resumes: number;
  active_batches: number;
  missing_requirements: string[];
  has_ai_key: boolean;
  total_units: number;
  bootstrapped_units: number;
  pending_bootstrap_units: number;
  is_bootstrap_complete: boolean;
  scheduler_active: boolean;
  is_running: boolean;
  active_phase: PipelinePhase;
  active_mode: PipelineMode;
}

export interface SchedulerControlResponse {
  active: boolean;
  current_action: string;
  next_slot: string | null;
  wait_seconds: number;
  message: string;
  is_running: boolean;
  active_phase: PipelinePhase;
  active_mode: PipelineMode;
  is_bootstrap_complete: boolean;
}

export const collectionService = {
  async getSourcesStatus(): Promise<SourcesQuarantineStatusResponse> {
    return apiRequest<SourcesQuarantineStatusResponse>('/collect/sources/status');
  },

  async checkSourcesUpdate(): Promise<JobSpyUpdateCheckResponse> {
    return apiRequest<JobSpyUpdateCheckResponse>('/collect/sources/check-update', {
      method: 'POST',
    });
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

  async getHuntSessions(limit = 30): Promise<HuntSession[]> {
    const params = new URLSearchParams({ limit: String(limit) });
    const res = await apiRequest<{ sessions: HuntSession[] }>(`/hunt/sessions?${params.toString()}`);
    return res.sessions || [];
  },

  async getHuntActivities(limit = 100, date?: string): Promise<HuntActivityItem[]> {
    const params = new URLSearchParams({ limit: String(limit) });
    if (date) params.set('date', date);
    const res = await apiRequest<{ activities: HuntActivityItem[] }>(
      `/hunt/activities?${params.toString()}`
    );
    return res.activities || [];
  },

  async getHuntStorageStats(): Promise<HuntStorageStats> {
    return apiRequest<HuntStorageStats>('/hunt/storage/stats');
  },

  async purgeHuntStorage(retentionDays = 20): Promise<HuntPurgeResult> {
    const params = new URLSearchParams({ retention_days: String(retentionDays) });
    return apiRequest<HuntPurgeResult>(`/hunt/maintenance/purge?${params.toString()}`, {
      method: 'POST',
      timeout: 60000,
    });
  },

  getLogStreamUrl(): string {
    return `${API_CONFIG.baseUrl}/logs/stream`;
  },

  async getSystemReadiness(): Promise<StartReadinessResponse> {
    return apiRequest<StartReadinessResponse>('/system/readiness');
  },

  async startBootstrapCrawl(resultsWanted = 20): Promise<SchedulerControlResponse> {
    const params = new URLSearchParams({ results_wanted: String(resultsWanted) });
    return apiRequest<SchedulerControlResponse>(`/collect/bootstrap?${params.toString()}`, {
      method: 'POST',
    });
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
