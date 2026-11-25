import { useState, useCallback, useEffect } from 'react';
import { Box, CircularProgress, Alert, Snackbar, useTheme } from '@mui/material';
import AppLayout from '@/components/layout/AppLayout';
import ProfileHeader from '@/components/profile/ProfileHeader';
import ResumeStrategyHub from '@/components/profile/ResumeStrategyHub';
import TargetSearchRolesSection from '@/components/profile/TargetSearchRolesSection';
import ExperienceSection from '@/components/profile/ExperienceSection';
import EducationSection from '@/components/profile/EducationSection';
import {
  CandidateProfileData,
  INITIAL_PROFILE,
  ResumeSlotItem,
  TargetRoleItem,
  ExperienceItem,
  EducationItem,
} from '@/types/profile';
import {
  profileService,
  toFrontendExperiences,
  toFrontendEducation,
  resumeService,
  toFrontendResumeSlot,
  searchRolesService,
  toFrontendTargetRole,
} from '@/services';
import { useUserProfile } from '@/context/UserProfileContext';

function BlueprintGrid({ children }: { children: React.ReactNode }) {
  const theme = useTheme();
  return (
    <Box
      sx={{
        position: 'relative',
        minHeight: '100vh',
        '&::before': {
          content: '""',
          position: 'absolute',
          top: 0,
          left: 0,
          right: 0,
          bottom: 0,
          backgroundImage: `
            linear-gradient(${theme.palette.divider} 1px, transparent 1px),
            linear-gradient(90deg, ${theme.palette.divider} 1px, transparent 1px)
          `,
          backgroundSize: '32px 32px',
          opacity: 0.35,
          zIndex: 0,
        },
        zIndex: 1,
      }}
    >
      {children}
    </Box>
  );
}

export default function ProfilePage() {
  const [profile, setProfile] = useState<CandidateProfileData>(INITIAL_PROFILE);
  const [isLoading, setIsLoading] = useState(true);
  const [feedback, setFeedback] = useState<{ message: string; severity: 'success' | 'error' } | null>(null);
  const { updateUserIdentity } = useUserProfile();

  const [expandedSections, setExpandedSections] = useState<Record<string, boolean>>({
    resumes: true,
    roles: true,
    experience: true,
    education: true,
  });

  const [editMode, setEditMode] = useState<Record<string, boolean>>({
    experience: false,
    education: false,
  });

  // Load candidate profile, resumes, and search roles on mount
  useEffect(() => {
    let isMounted = true;

    async function loadData() {
      try {
        setIsLoading(true);

        const [candRes, resumesRes, rolesRes] = await Promise.allSettled([
          profileService.getProfile(),
          resumeService.listResumes(),
          searchRolesService.listProfiles(),
        ]);

        if (!isMounted) return;

        let loadedCandidate = INITIAL_PROFILE;

        if (candRes.status === 'fulfilled' && candRes.value) {
          const val = candRes.value;
          loadedCandidate = {
            ...loadedCandidate,
            fullName: val.full_name || '',
            headline: val.headline || '',
            email: val.email || '',
            phone: val.phone || '',
            location: val.location || '',
            avatarUrl: val.avatar_url || '',
            linkedInUrl: val.linkedin_url || '',
            githubUrl: val.github_url || '',
            portfolioUrl: val.portfolio_url || '',
            leetcodeUrl: val.leetcode_url || '',
            experiences: toFrontendExperiences(val.experiences || []),
            education: toFrontendEducation(val.education || []),
          };
        }

        // Resumes (slots 1 to 4)
        const builtResumes: ResumeSlotItem[] = [1, 2, 3, 4].map((slotNum) => {
          if (resumesRes.status === 'fulfilled' && resumesRes.value?.resumes) {
            const summary = resumesRes.value.resumes.find((r) => r.slot === slotNum);
            if (summary) {
              return toFrontendResumeSlot(slotNum, summary);
            }
          }
          return {
            slot: slotNum,
            customName: `Resume Slot ${slotNum}`,
            yearsOfExperience: 0,
            isConfigured: false,
          };
        });
        loadedCandidate.resumes = builtResumes;

        // Search profiles
        if (rolesRes.status === 'fulfilled' && rolesRes.value) {
          loadedCandidate.targetRoles = rolesRes.value.map(toFrontendTargetRole);
        }

        // Fallback to local dev mock only if completely uninitialized in dev mode
        if (
          import.meta.env.DEV &&
          !loadedCandidate.fullName &&
          loadedCandidate.resumes.every((r) => !r.isConfigured) &&
          loadedCandidate.targetRoles.length === 0
        ) {
          try {
            const mod = await import('@/mocks/devProfile');
            if (mod?.DEV_MOCK_PROFILE && isMounted) {
              setProfile(mod.DEV_MOCK_PROFILE);
              updateUserIdentity(mod.DEV_MOCK_PROFILE.fullName, mod.DEV_MOCK_PROFILE.avatarUrl);
              setIsLoading(false);
              return;
            }
          } catch {
            // No local mock found
          }
        }

        setProfile(loadedCandidate);
        if (loadedCandidate.fullName || loadedCandidate.avatarUrl) {
          updateUserIdentity(loadedCandidate.fullName, loadedCandidate.avatarUrl);
        }
      } catch (err) {
        console.error('Failed to load initial profile data:', err);
      } finally {
        if (isMounted) setIsLoading(false);
      }
    }

    loadData();

    return () => {
      isMounted = false;
    };
  }, [updateUserIdentity]);

  const toggleSection = (key: string) => {
    setExpandedSections((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const handleEditSection = (section: string) => {
    setExpandedSections((prev) => ({ ...prev, [section]: true }));
    setEditMode((prev) => ({ ...prev, [section]: !prev[section] }));
  };

  const handleCloseEdit = (section: string) => {
    setEditMode((prev) => ({ ...prev, [section]: false }));
  };

  // Header Identity update (persists to SQLite)
  const handleUpdateIdentity = useCallback(
    async (updated: Partial<CandidateProfileData>) => {
      const merged = { ...profile, ...updated };
      setProfile(merged);

      if (updated.fullName !== undefined || updated.avatarUrl !== undefined) {
        updateUserIdentity(
          updated.fullName ?? profile.fullName,
          updated.avatarUrl ?? profile.avatarUrl
        );
      }

      try {
        await profileService.updateProfile(merged);
        setFeedback({ message: 'Profile updated', severity: 'success' });
      } catch (err) {
        console.error('Failed to update profile:', err);
        setFeedback({ message: 'Failed to save profile', severity: 'error' });
      }
    },
    [profile, updateUserIdentity]
  );

  // 4-Slot Resumes update (persists to SQLite + disk)
  const handleUpdateResume = useCallback(
    async (slot: number, updated: Partial<ResumeSlotItem>) => {
      const existing = profile.resumes.find((r) => r.slot === slot);
      const customName = updated.customName ?? existing?.customName ?? `Resume Slot ${slot}`;
      const rawMarkdown = updated.rawMarkdown ?? existing?.rawMarkdown ?? '';
      const yearsOfExperience = updated.yearsOfExperience ?? existing?.yearsOfExperience ?? 0.0;

      if (rawMarkdown.trim()) {
        try {
          const saved = await resumeService.saveResumeJson(slot, customName, rawMarkdown, yearsOfExperience);
          setProfile((prev) => ({
            ...prev,
            resumes: prev.resumes.map((r) =>
              r.slot === slot
                ? {
                    ...r,
                    ...updated,
                    fileName: saved.file_name,
                    fileSize: saved.char_count,
                    rawMarkdown: saved.raw_markdown,
                    updatedAt: saved.updated_at,
                    isConfigured: true,
                  }
                : r
            ),
          }));
          setFeedback({ message: `Resume Slot ${slot} saved`, severity: 'success' });
          return;
        } catch (err) {
          console.error('Failed to save resume slot:', err);
          setFeedback({ message: 'Failed to save resume', severity: 'error' });
        }
      }

      setProfile((prev) => ({
        ...prev,
        resumes: prev.resumes.map((r) => (r.slot === slot ? { ...r, ...updated } : r)),
      }));
    },
    [profile.resumes]
  );

  const handleClearResume = useCallback(async (slot: number) => {
    try {
      await resumeService.deleteResume(slot);
      setFeedback({ message: `Resume Slot ${slot} cleared`, severity: 'success' });
    } catch (err) {
      console.warn('Resume delete notice:', err);
    }

    setProfile((prev) => ({
      ...prev,
      resumes: prev.resumes.map((r) =>
        r.slot === slot
          ? {
              slot,
              customName: `Resume Slot ${slot}`,
              yearsOfExperience: 0,
              isConfigured: false,
              fileName: undefined,
              fileSize: undefined,
              rawMarkdown: undefined,
              updatedAt: undefined,
            }
          : r
      ),
    }));
  }, []);

  const handleSetPrimary = useCallback((slot: number) => {
    setProfile((prev) => {
      const target = prev.resumes.find((r) => r.slot === slot);
      const slot1 = prev.resumes.find((r) => r.slot === 1);
      if (!target || !slot1 || target.slot === 1) return prev;

      return {
        ...prev,
        resumes: prev.resumes.map((r) => {
          if (r.slot === 1) return { ...target, slot: 1 };
          if (r.slot === slot) return { ...slot1, slot: target.slot };
          return r;
        }),
      };
    });
  }, []);

  // Target Roles & Locations (Bento grid synced to search-profiles API)
  const handleRolesChange = useCallback(
    async (newRoles: TargetRoleItem[]) => {
      const currentIds = new Set(newRoles.map((r) => r.id));
      const deletedRoles = profile.targetRoles.filter((r) => !currentIds.has(r.id));

      for (const d of deletedRoles) {
        if (d.id && d.id.includes('-')) {
          try {
            await searchRolesService.deleteProfile(d.id);
          } catch (err) {
            console.warn('Failed to delete search profile:', err);
          }
        }
      }

      const persistedRoles: TargetRoleItem[] = [];
      for (const r of newRoles) {
        if (r.id && r.id.includes('-')) {
          try {
            const updated = await searchRolesService.updateProfile(r.id, r);
            persistedRoles.push(toFrontendTargetRole(updated));
          } catch {
            persistedRoles.push(r);
          }
        } else {
          try {
            const created = await searchRolesService.createProfile(r);
            persistedRoles.push(toFrontendTargetRole(created));
          } catch {
            persistedRoles.push(r);
          }
        }
      }

      setProfile((prev) => ({
        ...prev,
        targetRoles: persistedRoles,
      }));
      setFeedback({ message: 'Target search slots saved', severity: 'success' });
    },
    [profile.targetRoles]
  );

  // Experience Handlers (persists to SQLite)
  const handleExperiencesChange = useCallback(
    async (newExperiences: ExperienceItem[]) => {
      const merged = { ...profile, experiences: newExperiences };
      setProfile(merged);

      try {
        await profileService.updateProfile(merged);
        setFeedback({ message: 'Experience records saved', severity: 'success' });
      } catch (err) {
        console.error('Failed to save experiences:', err);
        setFeedback({ message: 'Failed to save experience records', severity: 'error' });
      }
    },
    [profile]
  );

  // Education Handlers (persists to SQLite)
  const handleEducationChange = useCallback(
    async (newEducation: EducationItem[]) => {
      const merged = { ...profile, education: newEducation };
      setProfile(merged);

      try {
        await profileService.updateProfile(merged);
        setFeedback({ message: 'Education records saved', severity: 'success' });
      } catch (err) {
        console.error('Failed to save education:', err);
        setFeedback({ message: 'Failed to save education records', severity: 'error' });
      }
    },
    [profile]
  );

  if (isLoading) {
    return (
      <AppLayout>
        <BlueprintGrid>
          <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '60vh' }}>
            <CircularProgress color="primary" />
          </Box>
        </BlueprintGrid>
      </AppLayout>
    );
  }

  return (
    <AppLayout>
      <BlueprintGrid>
        <Box sx={{ p: { xs: 2, md: 4 }, maxWidth: 1200, mx: 'auto', position: 'relative', zIndex: 2 }}>
          {/* Profile Header (Clean avatar box, inline editable name) */}
          <ProfileHeader profile={profile} onUpdate={handleUpdateIdentity} />

          {/* 4-Slot Resumes Hub */}
          <ResumeStrategyHub
            resumes={profile.resumes}
            expanded={expandedSections.resumes}
            onToggle={() => toggleSection('resumes')}
            onUpdateResume={handleUpdateResume}
            onClearResume={handleClearResume}
            onSetPrimary={handleSetPrimary}
          />

          {/* Target Roles & Locations (6-column Bento Grid, 5 slots max, side drawer) */}
          <TargetSearchRolesSection
            roles={profile.targetRoles}
            expanded={expandedSections.roles}
            onToggle={() => toggleSection('roles')}
            onRolesChange={handleRolesChange}
          />

          {/* Experience Section (BlockCard with side drawer) */}
          <ExperienceSection
            experiences={profile.experiences}
            onChange={handleExperiencesChange}
            expanded={expandedSections.experience}
            onToggle={() => toggleSection('experience')}
            onEdit={() => handleEditSection('experience')}
            isEditing={editMode.experience}
            onCloseEdit={() => handleCloseEdit('experience')}
          />

          {/* Education Section (BlockCard with side drawer) */}
          <EducationSection
            education={profile.education}
            onChange={handleEducationChange}
            expanded={expandedSections.education}
            onToggle={() => toggleSection('education')}
            onEdit={() => handleEditSection('education')}
            isEditing={editMode.education}
            onCloseEdit={() => handleCloseEdit('education')}
          />
        </Box>
      </BlueprintGrid>

      {/* Persistence Feedback Toast */}
      <Snackbar
        open={Boolean(feedback)}
        autoHideDuration={3000}
        onClose={() => setFeedback(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      >
        {feedback ? (
          <Alert
            onClose={() => setFeedback(null)}
            severity={feedback.severity}
            sx={{
              backgroundColor: '#1E1E1E',
              color: '#FFFFFF',
              border: '1px solid #333333',
            }}
          >
            {feedback.message}
          </Alert>
        ) : undefined}
      </Snackbar>
    </AppLayout>
  );
}
