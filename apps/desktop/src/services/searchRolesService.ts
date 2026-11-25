/**
 * Search Profiles API Service
 * Manages search roles and target keywords mapped to crawler queries
 */

import { apiRequest } from './client';
import { TargetRoleItem } from '@/types/profile';

export interface BackendSearchKeywords {
  keywords: string;
}

export interface BackendSearchProfile {
  profile_id: string;
  name: string;
  keywords_list: BackendSearchKeywords[];
  location: string;
  country_code: string;
  active: boolean;
  created_at: string;
  updated_at: string;
}

export interface SearchProfilePayload {
  name: string;
  keywords_list: BackendSearchKeywords[];
  location: string;
  country_code?: string;
  active?: boolean;
}

export function toFrontendTargetRole(profile: BackendSearchProfile): TargetRoleItem {
  const keywords = profile.keywords_list.flatMap((k) =>
    k.keywords
      .split(',')
      .map((term) => term.trim())
      .filter(Boolean)
  );

  return {
    id: profile.profile_id,
    role: profile.name,
    keywords,
    location: profile.location,
    isRemote: profile.location.toLowerCase().includes('remote'),
    locations: [profile.location],
  };
}

export function toBackendSearchProfilePayload(item: Partial<TargetRoleItem>): SearchProfilePayload {
  const kwString = (item.keywords || []).filter(Boolean).join(', ') || item.role || 'Software Engineer';
  return {
    name: item.role || 'Target Role',
    keywords_list: [{ keywords: kwString }],
    location: item.location || 'Bengaluru',
    country_code: 'india',
    active: true,
  };
}

export const searchRolesService = {
  async listProfiles(activeOnly: boolean = false): Promise<BackendSearchProfile[]> {
    return apiRequest<BackendSearchProfile[]>(`/search-profiles?active_only=${activeOnly}`, {
      method: 'GET',
    });
  },

  async createProfile(item: Partial<TargetRoleItem>): Promise<BackendSearchProfile> {
    const payload = toBackendSearchProfilePayload(item);
    return apiRequest<BackendSearchProfile>('/search-profiles', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async updateProfile(profileId: string, item: Partial<TargetRoleItem>): Promise<BackendSearchProfile> {
    const payload = toBackendSearchProfilePayload(item);
    return apiRequest<BackendSearchProfile>(`/search-profiles/${profileId}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },

  async deleteProfile(profileId: string): Promise<void> {
    return apiRequest<void>(`/search-profiles/${profileId}`, {
      method: 'DELETE',
    });
  },
};
