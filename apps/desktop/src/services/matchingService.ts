import { apiRequest } from './client';

export interface MatchingSettings {
  masked_api_key: string;
  has_api_key: boolean;
  selected_model: string;
  fallback_model: string;
  concurrency: number;
  match_threshold: number;
  updated_at: string;
  is_model_available?: boolean;
}

export interface MatchingSettingsUpdatePayload {
  openrouter_api_key?: string;
  selected_model?: string;
  fallback_model?: string;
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

  async testConnection(apiKey?: string): Promise<ConnectionTestResult> {
    const body = apiKey ? JSON.stringify({ api_key: apiKey }) : JSON.stringify({});
    return apiRequest<ConnectionTestResult>('/matching/test-connection', {
      method: 'POST',
      body,
    });
  },

  async listModels(refresh = false): Promise<OpenRouterModelItem[]> {
    return apiRequest<OpenRouterModelItem[]>(`/matching/models?refresh=${refresh}`);
  },
};
