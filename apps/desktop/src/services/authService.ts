import { apiRequest } from './client';

export interface PinStatus {
  is_configured: boolean;
}

export interface PinVerifyResult {
  valid: boolean;
}

export const authService = {
  async getPinStatus(): Promise<PinStatus> {
    return apiRequest<PinStatus>('/auth/pin-status');
  },

  async setupPin(pin: string): Promise<{ message: string }> {
    return apiRequest<{ message: string }>('/auth/pin-setup', {
      method: 'POST',
      body: JSON.stringify({ pin }),
    });
  },

  async verifyPin(pin: string): Promise<PinVerifyResult> {
    return apiRequest<PinVerifyResult>('/auth/pin-verify', {
      method: 'POST',
      body: JSON.stringify({ pin }),
    });
  },

  async resetPin(currentPin: string, newPin: string): Promise<{ message: string }> {
    return apiRequest<{ message: string }>('/auth/pin-reset', {
      method: 'POST',
      body: JSON.stringify({ current_pin: currentPin, new_pin: newPin }),
    });
  },
};
