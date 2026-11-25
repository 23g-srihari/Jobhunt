/**
 * Profile domain types for JobHunt Desktop
 */

export interface LocationPreference {
  city: string;
  state?: string;
  country: string;
  isRemote?: boolean;
}

export interface ExperienceItem {
  id: string;
  title: string;
  company: string;
  location?: string;
  startDate: string;
  endDate?: string;
  isCurrent: boolean;
  description: string;
}

export interface EducationItem {
  id: string;
  institution: string;
  degree: string;
  field: string;
  graduationDate: string;
  gpa?: string;
}

export interface TargetRoleItem {
  id: string;
  role: string;
  keywords: string[];
  location: string;
  isRemote: boolean;
  locations?: string[];
}

export interface ResumeSlotItem {
  slot: number; // 1 to 4
  customName: string;
  yearsOfExperience: number;
  fileName?: string;
  fileSize?: number;
  rawMarkdown?: string;
  updatedAt?: string;
  isConfigured: boolean;
}

export interface CandidateProfileData {
  fullName: string;
  headline: string;
  email: string;
  phone?: string;
  location: string;
  avatarUrl?: string;
  linkedInUrl?: string;
  githubUrl?: string;
  portfolioUrl?: string;
  leetcodeUrl?: string;
  resumes: ResumeSlotItem[];
  targetRoles: TargetRoleItem[];
  experiences: ExperienceItem[];
  education: EducationItem[];
}

/**
 * Pristine empty initial profile for production.
 * Contains no mock names, no hardcoded resumes, no mock experiences.
 */
export const INITIAL_PROFILE: CandidateProfileData = {
  fullName: '',
  headline: '',
  email: '',
  phone: '',
  location: '',
  resumes: [
    { slot: 1, customName: 'Resume Slot 1', yearsOfExperience: 0, isConfigured: false },
    { slot: 2, customName: 'Resume Slot 2', yearsOfExperience: 0, isConfigured: false },
    { slot: 3, customName: 'Resume Slot 3', yearsOfExperience: 0, isConfigured: false },
    { slot: 4, customName: 'Resume Slot 4', yearsOfExperience: 0, isConfigured: false },
  ],
  targetRoles: [],
  experiences: [],
  education: [],
};
