/**
 * Core Domain Types for JobHunt Desktop
 */

export type JobStatus = 
  | 'SAVED'
  | 'APPLIED'
  | 'INTERVIEWING'
  | 'OFFERED'
  | 'REJECTED'
  | 'ARCHIVED';

export interface User {
  id: string;
  email: string;
  name?: string;
  avatarUrl?: string;
}

export interface Job {
  id: string;
  title: string;
  company: string;
  location?: string;
  source: 'linkedin' | 'indeed' | 'naukri' | string;
  url: string;
  status: JobStatus;
  pipelineStage?: string;
  matchScore?: number;
  matchTier?: string;
  matchRationale?: string;
  description?: string;
  postedAt?: string;
  salaryMin?: number;
  salaryMax?: number;
  salaryCurrency?: string;
  createdAt: string;
  updatedAt: string;
}

export interface Activity {
  id: string;
  type: string;
  message: string;
  timestamp: string;
  metadata?: Record<string, unknown>;
}

export interface SystemReadiness {
  canStart: boolean;
  totalResumes: number;
  activeBatches: number;
  missingRequirements: string[];
  isBootstrapComplete: boolean;
  schedulerActive: boolean;
}
