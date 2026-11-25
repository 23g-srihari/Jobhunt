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
  clear_api_key?: boolean;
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
};
