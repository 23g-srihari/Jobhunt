export type JobStatus =
  | 'TAILORED'
  | 'APPLIED'
  | 'SCREENING'
  | 'TECHNICAL'
  | 'ACCEPTED'
  | 'GHOSTED'
  | 'REJECTED';

export type ReferralRelationship = 'direct' | '1st-degree' | '2nd-degree' | 'alumni' | 'recruiter';

export type ReferralStatus = 'available' | 'requested' | 'connected' | 'no-response' | 'declined' | 'accepted' | 'pending';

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

export interface InterviewRoundItem {
  round_number: number;
  round_name: string;
  focus_areas: string;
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
  isRemote?: boolean;
  matchScore: number;
  match_score?: number;
  accuracyScore?: number;
  status: JobStatus;
  sourceUrl?: string;
  directJobLink?: string;
  salary?: string;
  postedDate?: string;
  appliedDate?: string;
  createdAt?: string;
  collectedAt?: string;
  description?: string;
  jdRawText?: string;
  matchRationale?: string;
  matchedResumeSlot?: number;
  matchedResumeName?: string;
  experienceRequiredRange?: string;
  requiredSkills?: string[];
  preferredSkills?: string[];
  interviewPrepTopics?: string[];
  interviewRounds?: InterviewRoundItem[];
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
