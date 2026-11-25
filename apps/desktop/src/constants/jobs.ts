import { JobStatus, CompanyTier } from '@/types/job';

export interface JobStatusDetail {
  label: string;
  color: string;
  bgColor: string;
}

export const JOB_STATUSES: Record<JobStatus, JobStatusDetail> = {
  TAILORED: { label: 'Tailored', color: '#FFFFFF', bgColor: 'rgba(255, 255, 255, 0.1)' },
  APPLIED: { label: 'Applied', color: '#3B82F6', bgColor: 'rgba(59, 130, 246, 0.1)' },
  SCREENING: { label: 'Screening', color: '#00A3FF', bgColor: 'rgba(0, 163, 255, 0.1)' },
  TECHNICAL: { label: 'Technical', color: '#A855F7', bgColor: 'rgba(168, 85, 247, 0.1)' },
  GHOSTED: { label: 'Ghosted', color: '#6B7280', bgColor: 'rgba(107, 114, 128, 0.1)' },
  REJECTED: { label: 'Rejected', color: '#EF4444', bgColor: 'rgba(239, 68, 68, 0.1)' },
};

export const COMPANY_TIERS: Record<CompanyTier, { label: string; color: string }> = {
  0: { label: 'Dream', color: '#A855F7' },
  1: { label: 'Big Tech', color: '#3B82F6' },
  2: { label: 'Growth', color: '#22C55E' },
  3: { label: 'YC Startups', color: '#F59E0B' },
  4: { label: 'VC Funded', color: '#71717A' },
  5: { label: 'Seed Stage', color: '#52525B' },
};

export function getStatusConfig(status: string): JobStatusDetail {
  return JOB_STATUSES[status as JobStatus] || { label: status, color: '#FFFFFF', bgColor: 'rgba(255, 255, 255, 0.1)' };
}

export function getTierColor(tier?: CompanyTier): string {
  if (tier !== undefined && COMPANY_TIERS[tier]) {
    return COMPANY_TIERS[tier].color;
  }
  return '#FF4D00';
}

export function getScoreColor(score: number): string {
  if (score >= 80) return '#22C55E';
  if (score >= 70) return '#3B82F6';
  return '#F59E0B';
}
