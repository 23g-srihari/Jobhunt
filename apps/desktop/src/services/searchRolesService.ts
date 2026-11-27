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

const COUNTRY_SUFFIX_RULES: Array<[RegExp, string]> = [
  [/\b(usa|u\.s\.a\.|united states)\b/i, 'usa'],
  [/\b(uk|u\.k\.|united kingdom|england|scotland)\b/i, 'uk'],
  [/\bcanada\b/i, 'canada'],
  [/\bgermany\b/i, 'germany'],
  [/\bsingapore\b/i, 'singapore'],
  [/\baustralia\b/i, 'australia'],
  [/\b(uae|u\.a\.e\.|dubai|abu dhabi)\b/i, 'uae'],
];

export function inferCountryCodeFromLocation(location: string): string {
  for (const [pattern, code] of COUNTRY_SUFFIX_RULES) {
    if (pattern.test(location)) {
      return code;
    }
  }
  return 'india';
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
  const cleanKeywords = (item.keywords || []).map((k) => k.trim()).filter(Boolean);
  const kwString = cleanKeywords.join(', ') || (item.role || '').trim();
  const cleanLocation = (item.location || item.locations?.[0] || '').trim();

  if (!kwString) {
    throw new Error('At least 1 target keyword is required.');
  }
  if (!cleanLocation) {
    throw new Error('Target location is required.');
  }

  return {
    name: (item.role || kwString).trim(),
    keywords_list: [{ keywords: kwString }],
    location: cleanLocation,
    country_code: inferCountryCodeFromLocation(cleanLocation),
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
