export type JobStatus =
  | 'TAILORED'
  | 'APPLIED'
  | 'SCREENING'
  | 'TECHNICAL'
  | 'GHOSTED'
  | 'REJECTED';

export type CompanyTier = 0 | 1 | 2 | 3 | 4 | 5;

export type ReferralRelationship = 'direct' | '1st-degree' | '2nd-degree' | 'alumni' | 'recruiter';

export type ReferralStatus = 'available' | 'requested' | 'connected' | 'no-response' | 'declined' | 'accepted' | 'pending';

export interface CompanyConfig {
  tier: CompanyTier;
  label: string;
  color: string;
  matchThreshold: number;
}

export interface StatusConfig {
  label: string;
  color: string;
  order: number;
}

export interface Referral {
  id: string;
  name: string;
  relationship: ReferralRelationship;
  status: ReferralStatus;
  priority: number;
  lastContacted?: string;
  company: string;
  jobTitle?: string;
  role?: string;
  linkedIn?: string;
  email?: string;
  jobId?: string;
  notes?: string;
}

export interface InterviewPrepKit {
  company_insight: string;
  top_questions: string[];
  technical_prep: string[];
  star_answers: string[];
}

export interface Job {
  id: string;
  title: string;
  company: string;
  location?: string;
  matchScore: number;
  match_score?: number;
  accuracyScore?: number;
  tier?: CompanyTier;
  status: JobStatus;
  sourceUrl?: string;
  salary?: string;
  postedDate?: string;
  appliedDate?: string;
  createdAt?: string;
  description?: string;
  jdRawText?: string;
  requiredSkills?: string[];
  preferredSkills?: string[];
  notes?: string;
  referral_pitch?: string;
  prep_kit?: InterviewPrepKit;
  referrals: Referral[];
  source?: string;
}

export interface Activity {
  id: string;
  type: string;
  title: string;
  date: string;
  description: string;
  color: string;
}
