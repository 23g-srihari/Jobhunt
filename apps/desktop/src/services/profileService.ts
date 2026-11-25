/**
 * Candidate Profile API Service
 * Handles persistence of candidate identity, experience, and education to SQLite
 */

import { apiRequest } from './client';
import { CandidateProfileData, ExperienceItem, EducationItem } from '@/types/profile';

export interface BackendExperienceItem {
  id: string;
  title: string;
  company: string;
  location?: string | null;
  start_date: string;
  end_date?: string | null;
  is_current: boolean;
  description: string;
}

export interface BackendEducationItem {
  id: string;
  institution: string;
  degree: string;
  field: string;
  graduation_date: string;
  gpa?: string | null;
}

export interface BackendCandidateProfile {
  full_name: string;
  headline: string;
  email: string;
  phone: string;
  location: string;
  avatar_url: string;
  linkedin_url: string;
  github_url: string;
  portfolio_url: string;
  leetcode_url: string;
  experiences: BackendExperienceItem[];
  education: BackendEducationItem[];
  created_at?: string | null;
  updated_at?: string | null;
}

export function toFrontendExperiences(items: BackendExperienceItem[]): ExperienceItem[] {
  return items.map((item) => ({
    id: item.id,
    title: item.title,
    company: item.company,
    location: item.location || undefined,
    startDate: item.start_date,
    endDate: item.end_date || undefined,
    isCurrent: item.is_current,
    description: item.description,
  }));
}

export function toBackendExperiences(items: ExperienceItem[]): BackendExperienceItem[] {
  return items.map((item) => ({
    id: item.id,
    title: item.title,
    company: item.company,
    location: item.location || null,
    start_date: item.startDate,
    end_date: item.endDate || null,
    is_current: item.isCurrent,
    description: item.description,
  }));
}

export function toFrontendEducation(items: BackendEducationItem[]): EducationItem[] {
  return items.map((item) => ({
    id: item.id,
    institution: item.institution,
    degree: item.degree,
    field: item.field,
    graduationDate: item.graduation_date,
    gpa: item.gpa || undefined,
  }));
}

export function toBackendEducation(items: EducationItem[]): BackendEducationItem[] {
  return items.map((item) => ({
    id: item.id,
    institution: item.institution,
    degree: item.degree,
    field: item.field,
    graduation_date: item.graduationDate,
    gpa: item.gpa || null,
  }));
}

export const profileService = {
  async getProfile(): Promise<BackendCandidateProfile> {
    return apiRequest<BackendCandidateProfile>('/candidate-profile', {
      method: 'GET',
    });
  },

  async updateProfile(profile: Partial<CandidateProfileData>): Promise<BackendCandidateProfile> {
    const payload = {
      full_name: profile.fullName ?? '',
      headline: profile.headline ?? '',
      email: profile.email ?? '',
      phone: profile.phone ?? '',
      location: profile.location ?? '',
      avatar_url: profile.avatarUrl ?? '',
      linkedin_url: profile.linkedInUrl ?? '',
      github_url: profile.githubUrl ?? '',
      portfolio_url: profile.portfolioUrl ?? '',
      leetcode_url: profile.leetcodeUrl ?? '',
      experiences: profile.experiences ? toBackendExperiences(profile.experiences) : [],
      education: profile.education ? toBackendEducation(profile.education) : [],
    };

    return apiRequest<BackendCandidateProfile>('/candidate-profile', {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },
};
