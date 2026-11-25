/**
 * Resumes API Service
 * Manages the 4 markdown resume slots stored on disk and SQLite
 */

import { apiRequest } from './client';
import { ResumeSlotItem } from '@/types/profile';

export interface BackendResumeSummary {
  slot: number;
  custom_name: string;
  years_of_experience: number;
  file_name: string;
  char_count: number;
  created_at: string;
  updated_at: string;
}

export interface BackendResumeDetail extends BackendResumeSummary {
  raw_markdown: string;
}

export interface BackendResumeListResponse {
  total_resumes: number;
  max_slots: number;
  can_start_collection: boolean;
  resumes: BackendResumeSummary[];
}

export function toFrontendResumeSlot(
  slot: number,
  summary?: BackendResumeSummary,
  rawMarkdown?: string
): ResumeSlotItem {
  if (!summary) {
    return {
      slot,
      customName: `Resume Slot ${slot}`,
      yearsOfExperience: 0,
      isConfigured: false,
    };
  }

  return {
    slot: summary.slot,
    customName: summary.custom_name,
    yearsOfExperience: summary.years_of_experience,
    fileName: summary.file_name,
    fileSize: summary.char_count,
    rawMarkdown,
    updatedAt: summary.updated_at,
    isConfigured: true,
  };
}

export const resumeService = {
  async listResumes(): Promise<BackendResumeListResponse> {
    return apiRequest<BackendResumeListResponse>('/resumes', {
      method: 'GET',
    });
  },

  async getResume(slot: number): Promise<BackendResumeDetail> {
    return apiRequest<BackendResumeDetail>(`/resumes/${slot}`, {
      method: 'GET',
    });
  },

  async saveResumeJson(
    slot: number,
    customName: string,
    rawMarkdown: string,
    yearsOfExperience: number = 0.0
  ): Promise<BackendResumeDetail> {
    return apiRequest<BackendResumeDetail>(`/resumes/${slot}`, {
      method: 'POST',
      body: JSON.stringify({
        custom_name: customName,
        years_of_experience: yearsOfExperience,
        raw_markdown: rawMarkdown,
      }),
    });
  },

  async uploadResumeFile(
    slot: number,
    customName: string,
    file: File,
    yearsOfExperience: number = 0.0
  ): Promise<BackendResumeDetail> {
    const formData = new FormData();
    formData.append('custom_name', customName);
    formData.append('years_of_experience', yearsOfExperience.toString());
    formData.append('file', file);

    return apiRequest<BackendResumeDetail>(`/resumes/${slot}/upload`, {
      method: 'POST',
      body: formData,
    });
  },

  async deleteResume(slot: number): Promise<void> {
    return apiRequest<void>(`/resumes/${slot}`, {
      method: 'DELETE',
    });
  },
};
