import { apiRequest } from './client';
import { InterviewRoundItem, Job, JobStatus } from '@/types/job';

export interface MatchingSettings {
  masked_api_key: string;
  has_api_key: boolean;
  selected_model: string;
  fallback_model: string;
  hybrid_mode_enabled?: boolean;
  manual_free_only?: boolean;
  paid_spend_cap_usd?: number;
  concurrency: number;
  match_threshold: number;
  spend_baseline_usd?: number;
  remote_spend_baseline_usd?: number;
  budget_unlocked_at?: string | null;
  updated_at: string;
  is_model_available?: boolean;
}

export interface MatchingSettingsUpdatePayload {
  openrouter_api_key?: string;
  clear_api_key?: boolean;
  selected_model?: string;
  fallback_model?: string;
  hybrid_mode_enabled?: boolean;
  manual_free_only?: boolean;
  paid_spend_cap_usd?: number;
  concurrency?: number;
  match_threshold?: number;
}

export interface ConnectionTestResult {
  status: string;
  valid: boolean;
  message: string;
}

export interface OpenRouterModelItem {
  id: string;
  name: string;
  context_length: number;
  prompt_price_per_m: number;
  cached_prompt_price_per_m: number;
  completion_price_per_m: number;
  supports_caching: boolean;
  is_free: boolean;
}

export interface ModelUsageItem {
  model: string;
  is_free: boolean;
  input_tokens: number;
  cached_tokens: number;
  output_tokens: number;
  total_tokens: number;
  requests: number;
  cost_usd: number;
}

export interface TokenUsagePeriod {
  input_tokens: number;
  cached_tokens: number;
  output_tokens: number;
  total_tokens: number;
  requests: number;
  cost_usd: number;
  by_model: ModelUsageItem[];
}

export interface OpenRouterCreditUsage {
  usage_usd: number;
  usage_daily_usd: number;
  usage_weekly_usd: number;
  usage_monthly_usd: number;
  limit_usd?: number | null;
  limit_remaining_usd?: number | null;
  limit_reset?: string | null;
  account_balance_usd?: number | null;
  total_credits_usd?: number | null;
  free_requests_used?: number | null;
  free_requests_limit?: number | null;
  free_requests_remaining?: number | null;
  is_free_tier: boolean;
  label?: string | null;
}

export interface MatchingTokenUsageResponse {
  daily: TokenUsagePeriod;
  monthly: TokenUsagePeriod;
  yearly: TokenUsagePeriod;
  all_time: TokenUsagePeriod;
  selected_model?: string;
  hybrid_mode_enabled?: boolean;
  paid_spend_cap_usd?: number;
  lifetime_spend_usd?: number;
  cycle_spend_usd?: number;
  cycle_remaining_usd?: number;
  spend_baseline_usd?: number;
  budget_unlocked_at?: string | null;
  free_only_locked?: boolean;
  spend_cap_locked?: boolean;
  manual_free_only?: boolean;
  last_model?: string | null;
  last_recorded_at?: string | null;
  synced_at?: string | null;
  has_api_key: boolean;
  openrouter_credits?: OpenRouterCreditUsage | null;
}

export interface ApprovedJobSummaryItem {
  job_id: string;
  source: string;
  role: string;
  company: string;
  location: string;
  job_link: string;
  direct_job_link?: string | null;
  date_posted?: string | null;
  is_remote: boolean;
  matched_slot: number;
  matched_name: string;
  score: number;
  rationale: string;
  salary_estimate: string;
  pipeline_stage: string;
  is_applied: boolean;
  applied_at?: string | null;
  created_at: string;
}

export interface ApprovedJobsListResponse {
  total_count: number;
  jobs: ApprovedJobSummaryItem[];
}

export interface ApprovedJobDetailItem {
  job_id: string;
  source: string;
  role: string;
  company: string;
  location: string;
  job_link: string;
  direct_job_link?: string | null;
  date_posted?: string | null;
  description?: string | null;
  is_remote: boolean;
  collected_at: string;
  matched_resume_slot: number;
  matched_name: string;
  score: number;
  experience_required_range: string;
  match_rationale: string;
  top_matching_skills: string[];
  critical_gaps: string[];
  salary_estimate: string;
  interview_prep_topics: string[];
  interview_rounds: InterviewRoundItem[];
  referral_message: string;
  all_scores: unknown[];
  pipeline_stage: string;
  user_notes: string;
  is_applied: boolean;
  applied_at?: string | null;
  created_at: string;
}

export interface JobStageUpdateResponse {
  job_id: string;
  pipeline_stage: JobStatus;
  is_applied: boolean;
  applied_at?: string | null;
  message: string;
}

export interface JobNotesUpdateResponse {
  job_id: string;
  user_notes: string;
  message: string;
}

export interface MatchingTelemetryResponse {
  raw_jobs_found: number;
  approved_jobs_total: number;
  high_quality_count: number;
  match_threshold: number;
  tailored_count: number;
  applied_count: number;
  interviews_count: number;
  accepted_count: number;
  rejected_count: number;
  ghosted_count: number;
}

const VALID_JOB_STATUSES: ReadonlySet<string> = new Set([
  'TAILORED',
  'APPLIED',
  'SCREENING',
  'TECHNICAL',
  'ACCEPTED',
  'GHOSTED',
  'REJECTED',
]);

export function normalizeJobStatus(stage?: string | null, isApplied = false): JobStatus {
  const upper = (stage || '').trim().toUpperCase();
  if (VALID_JOB_STATUSES.has(upper)) {
    return upper as JobStatus;
  }
  return isApplied ? 'APPLIED' : 'TAILORED';
}

export function mapSummaryToJob(item: ApprovedJobSummaryItem): Job {
  return {
    id: item.job_id,
    title: item.role,
    company: item.company || 'Unknown Company',
    location: item.location || (item.is_remote ? 'Remote' : 'Not specified'),
    isRemote: item.is_remote,
    matchScore: item.score,
    status: normalizeJobStatus(item.pipeline_stage, item.is_applied),
    sourceUrl: item.direct_job_link || item.job_link,
    directJobLink: item.direct_job_link || undefined,
    salary: item.salary_estimate,
    postedDate: item.date_posted || item.created_at,
    appliedDate: item.applied_at || undefined,
    createdAt: item.created_at,
    matchRationale: item.rationale,
    matchedResumeSlot: item.matched_slot,
    matchedResumeName: item.matched_name,
    source: item.source,
    referrals: [],
  };
}

export function mapDetailToJob(item: ApprovedJobDetailItem): Job {
  return {
    id: item.job_id,
    title: item.role,
    company: item.company || 'Unknown Company',
    location: item.location || (item.is_remote ? 'Remote' : 'Not specified'),
    isRemote: item.is_remote,
    matchScore: item.score,
    status: normalizeJobStatus(item.pipeline_stage, item.is_applied),
    sourceUrl: item.direct_job_link || item.job_link,
    directJobLink: item.direct_job_link || undefined,
    salary: item.salary_estimate,
    postedDate: item.date_posted || item.created_at,
    appliedDate: item.applied_at || undefined,
    createdAt: item.created_at,
    collectedAt: item.collected_at,
    description: item.description || '',
    jdRawText: item.description || '',
    matchRationale: item.match_rationale,
    matchedResumeSlot: item.matched_resume_slot,
    matchedResumeName: item.matched_name,
    experienceRequiredRange: item.experience_required_range,
    requiredSkills: item.top_matching_skills,
    preferredSkills: item.critical_gaps,
    interviewPrepTopics: item.interview_prep_topics,
    interviewRounds: item.interview_rounds,
    notes: item.user_notes || '',
    referral_pitch: item.referral_message || '',
    source: item.source,
    referrals: [],
  };
}

export const matchingService = {
  async getSettings(): Promise<MatchingSettings> {
    return apiRequest<MatchingSettings>('/matching/settings');
  },

  async updateSettings(payload: MatchingSettingsUpdatePayload): Promise<MatchingSettings> {
    return apiRequest<MatchingSettings>('/matching/settings', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async testOpenRouterKey(apiKey?: string): Promise<ConnectionTestResult> {
    return apiRequest<ConnectionTestResult>('/matching/test-connection', {
      method: 'POST',
      body: JSON.stringify({ api_key: apiKey || '' }),
    });
  },

  testConnection(apiKey?: string): Promise<ConnectionTestResult> {
    return this.testOpenRouterKey(apiKey);
  },

  async deleteApiKey(): Promise<MatchingSettings> {
    return this.updateSettings({ clear_api_key: true });
  },

  async getAvailableModels(refresh = false): Promise<OpenRouterModelItem[]> {
    return apiRequest<OpenRouterModelItem[]>(`/matching/models?refresh=${refresh}`);
  },

  listModels(refresh = false): Promise<OpenRouterModelItem[]> {
    return this.getAvailableModels(refresh);
  },

  async getTelemetry(): Promise<MatchingTelemetryResponse> {
    return apiRequest<MatchingTelemetryResponse>('/matching/telemetry');
  },

  async getTokenUsage(): Promise<MatchingTokenUsageResponse> {
    return apiRequest<MatchingTokenUsageResponse>('/matching/usage');
  },

  async unlockBudgetCycle(): Promise<MatchingTokenUsageResponse> {
    return apiRequest<MatchingTokenUsageResponse>('/matching/usage/unlock-budget', {
      method: 'POST',
    });
  },

  async toggleManualFreeOnly(manualFreeOnly: boolean): Promise<MatchingTokenUsageResponse> {
    return apiRequest<MatchingTokenUsageResponse>('/matching/usage/free-only', {
      method: 'POST',
      body: JSON.stringify({ manual_free_only: manualFreeOnly }),
    });
  },

  async getApprovedJobs(params: {
    limit?: number;
    offset?: number;
    min_score?: number;
    pipeline_stage?: JobStatus;
    matched_slot?: number;
  } = {}): Promise<ApprovedJobsListResponse> {
    const query = new URLSearchParams();
    query.set('limit', String(params.limit ?? 200));
    query.set('offset', String(params.offset ?? 0));
    query.set('min_score', String(params.min_score ?? 0));
    if (params.pipeline_stage) query.set('pipeline_stage', params.pipeline_stage);
    if (params.matched_slot !== undefined) query.set('matched_slot', String(params.matched_slot));
    return apiRequest<ApprovedJobsListResponse>(`/matching/approved-jobs?${query.toString()}`);
  },

  async getAllApprovedJobs(minScore = 0): Promise<Job[]> {
    const pageSize = 200;
    const first = await this.getApprovedJobs({ limit: pageSize, offset: 0, min_score: minScore });
    const allItems = [...first.jobs];
    let offset = pageSize;
    while (allItems.length < first.total_count) {
      const page = await this.getApprovedJobs({ limit: pageSize, offset, min_score: minScore });
      if (page.jobs.length === 0) break;
      allItems.push(...page.jobs);
      offset += pageSize;
    }
    return allItems.map(mapSummaryToJob);
  },

  async getApprovedJobDetail(jobId: string): Promise<ApprovedJobDetailItem> {
    return apiRequest<ApprovedJobDetailItem>(
      `/matching/approved-jobs/${encodeURIComponent(jobId)}`
    );
  },

  async updateJobStage(jobId: string, stage: JobStatus): Promise<JobStageUpdateResponse> {
    return apiRequest<JobStageUpdateResponse>(
      `/matching/approved-jobs/${encodeURIComponent(jobId)}/stage`,
      {
        method: 'PATCH',
        body: JSON.stringify({ stage }),
      }
    );
  },

  async updateJobNotes(jobId: string, notes: string): Promise<JobNotesUpdateResponse> {
    return apiRequest<JobNotesUpdateResponse>(
      `/matching/approved-jobs/${encodeURIComponent(jobId)}/notes`,
      {
        method: 'PATCH',
        body: JSON.stringify({ notes }),
      }
    );
  },
};
