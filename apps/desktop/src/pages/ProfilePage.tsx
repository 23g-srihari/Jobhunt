import { useState, useCallback, useEffect } from 'react';
import { Box, CircularProgress, useTheme } from '@mui/material';
import AppLayout from '@/components/layout/AppLayout';
import NotificationSnackbar from '@/components/common/NotificationSnackbar';
import ProfileHeader from '@/components/profile/ProfileHeader';
import TokenUsageSection from '@/components/profile/TokenUsageSection';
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
  matchingService,
  MatchingTokenUsageResponse,
  collectionService,
  LogEventItem,
} from '@/services';
import { useUserProfile } from '@/context/UserProfileContext';

const MAX_RESUMES = 4;
const MAX_TARGET_ROLES = 5;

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
  const [tokenUsage, setTokenUsage] = useState<MatchingTokenUsageResponse | null>(null);
  const [loadingUsage, setLoadingUsage] = useState(false);
  const [unlockingBudget, setUnlockingBudget] = useState(false);
  const [togglingFreeOnly, setTogglingFreeOnly] = useState(false);
  const [feedback, setFeedback] = useState<{ message: string; severity: 'success' | 'error' } | null>(null);
  const { updateUserIdentity } = useUserProfile();

  const [expandedSections, setExpandedSections] = useState<Record<string, boolean>>({
    usage: true,
    resumes: true,
    roles: true,
    experience: true,
    education: true,
  });

  const [editMode, setEditMode] = useState<Record<string, boolean>>({
    experience: false,
    education: false,
  });

  const fetchTokenUsage = useCallback(async (silent = false) => {
    if (!silent) setLoadingUsage(true);
    try {
      const res = await matchingService.getTokenUsage();
      setTokenUsage(res);
    } catch {
      // Preserve last fetched token totals cleanly
    } finally {
      if (!silent) setLoadingUsage(false);
    }
  }, []);

  const handleUnlockBudget = useCallback(async () => {
    setUnlockingBudget(true);
    try {
      const res = await matchingService.unlockBudgetCycle();
      setTokenUsage(res);
      const cap = res.paid_spend_cap_usd ?? 10;
      setFeedback({
        message: `New $${cap.toFixed(2)} paid spend cycle unlocked — configured model routing restored.`,
        severity: 'success',
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to unlock new budget cycle';
      setFeedback({ message: msg, severity: 'error' });
    } finally {
      setUnlockingBudget(false);
    }
  }, []);

  const handleToggleFreeOnly = useCallback(async (nextFreeOnly: boolean) => {
    setTogglingFreeOnly(true);
    try {
      const res = await matchingService.toggleManualFreeOnly(nextFreeOnly);
      setTokenUsage(res);
      setFeedback({
        message: nextFreeOnly
          ? 'Free Models Only enabled — paid models stopped and evaluations will use :free models with jittered retry.'
          : 'Manual Free-Only disabled — saved paid model & concurrency restored.',
        severity: 'success',
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to toggle Free Models Only';
      setFeedback({ message: msg, severity: 'error' });
    } finally {
      setTogglingFreeOnly(false);
    }
  }, []);

  // Load candidate profile, resumes, search roles, and token usage on mount
  useEffect(() => {
    let isMounted = true;

    async function loadData() {
      try {
        setIsLoading(true);

        const [candRes, resumesRes, rolesRes, usageRes] = await Promise.allSettled([
          profileService.getProfile(),
          resumeService.listResumes(),
          searchRolesService.listProfiles(),
          matchingService.getTokenUsage(),
        ]);

        if (!isMounted) return;

        let loadedCandidate = INITIAL_PROFILE;

        if (candRes.status === 'fulfilled' && candRes.value) {
          const val = candRes.value;
          loadedCandidate = {
            ...loadedCandidate,
            fullName: val.full_name || '',
            avatarUrl: val.avatar_url || '',
            experiences: toFrontendExperiences(val.experiences || []),
            education: toFrontendEducation(val.education || []),
          };
        }

        if (usageRes.status === 'fulfilled') {
          setTokenUsage(usageRes.value);
        }

        // Resumes (slots 1 to 4) + hydrate markdown details so edits preserve content
        const summaries = resumesRes.status === 'fulfilled' ? resumesRes.value?.resumes || [] : [];
        const markdownBySlot = new Map<number, string>();
        if (summaries.length > 0) {
          const detailResults = await Promise.allSettled(
            summaries.map((s) => resumeService.getResume(s.slot))
          );
          if (!isMounted) return;
          for (const res of detailResults) {
            if (res.status === 'fulfilled') {
              markdownBySlot.set(res.value.slot, res.value.raw_markdown);
            }
          }
        }

        const builtResumes: ResumeSlotItem[] = [1, 2, 3, 4].map((slotNum) => {
          const summary = summaries.find((r) => r.slot === slotNum);
          if (summary) {
            return toFrontendResumeSlot(slotNum, summary, markdownBySlot.get(slotNum));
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

  // Real-time token usage sync via SSE events, window focus, and 10s live polling
  useEffect(() => {
    const eventSource = new EventSource(collectionService.getLogStreamUrl());
    eventSource.onmessage = (event) => {
      try {
        const parsed = JSON.parse(event.data) as LogEventItem;
        const src = (parsed?.source || '').toUpperCase();
        const msg = (parsed?.message || '').toLowerCase();
        if (
          src === 'AI_MATCHER' &&
          (msg.includes('finished') ||
            msg.includes('approved') ||
            msg.includes('updated ai matching settings') ||
            msg.includes('connection test') ||
            msg.includes('recovered') ||
            msg.includes('switching') ||
            msg.includes('manual budget unlock') ||
            msg.includes('free-only') ||
            msg.includes('budget') ||
            msg.includes('spend cap'))
        ) {
          void fetchTokenUsage(true);
        }
      } catch {
        // Ignore heartbeat frames
      }
    };

    const handleFocus = () => {
      void fetchTokenUsage(true);
    };
    const handleVisibilityChange = () => {
      if (!document.hidden) {
        void fetchTokenUsage(true);
      }
    };
    window.addEventListener('focus', handleFocus);
    document.addEventListener('visibilitychange', handleVisibilityChange);

    const pollTimer = window.setInterval(() => {
      if (!document.hidden) {
        void fetchTokenUsage(true);
      }
    }, 10_000);

    return () => {
      eventSource.close();
      window.removeEventListener('focus', handleFocus);
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      window.clearInterval(pollTimer);
    };
  }, [fetchTokenUsage]);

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
      if (slot < 1 || slot > MAX_RESUMES) {
        setFeedback({ message: `Maximum ${MAX_RESUMES} resume slots allowed.`, severity: 'error' });
        return;
      }

      const existing = profile.resumes.find((r) => r.slot === slot);
      const customName = updated.customName ?? existing?.customName ?? `Resume Slot ${slot}`;
      const rawMarkdown = updated.rawMarkdown ?? existing?.rawMarkdown ?? '';
      const yearsOfExperience = updated.yearsOfExperience ?? existing?.yearsOfExperience ?? 0.0;

      if (rawMarkdown.trim().length < 10) {
        setFeedback({
          message: 'Resume markdown must contain at least 10 characters.',
          severity: 'error',
        });
        return;
      }

      try {
        const saved = await resumeService.saveResumeJson(slot, customName, rawMarkdown, yearsOfExperience);
        const mapped = toFrontendResumeSlot(slot, saved, saved.raw_markdown);
        setProfile((prev) => ({
          ...prev,
          resumes: prev.resumes.map((r) => (r.slot === slot ? mapped : r)),
        }));
        setFeedback({ message: `Saved ${customName} to slot ${slot}`, severity: 'success' });
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Failed to save resume';
        setFeedback({ message: msg, severity: 'error' });
      }
    },
    [profile.resumes]
  );

  const handleClearResume = useCallback(async (slot: number) => {
    try {
      await resumeService.deleteResume(slot);
      setFeedback({ message: `Resume Slot ${slot} cleared`, severity: 'success' });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to clear resume';
      setFeedback({ message: msg, severity: 'error' });
      return;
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

  // Target Roles & Locations (Bento grid synced to search-profiles API, max 5)
  const handleRolesChange = useCallback(
    async (newRoles: TargetRoleItem[]) => {
      if (newRoles.length > MAX_TARGET_ROLES) {
        setFeedback({
          message: `Maximum ${MAX_TARGET_ROLES} Target Roles & Locations allowed.`,
          severity: 'error',
        });
        return;
      }

      const currentIds = new Set(newRoles.map((r) => r.id));
      const deletedRoles = profile.targetRoles.filter((r) => !currentIds.has(r.id));

      for (const d of deletedRoles) {
        if (d.id && d.id.includes('-')) {
          try {
            await searchRolesService.deleteProfile(d.id);
          } catch (err) {
            const msg = err instanceof Error ? err.message : 'Failed to delete search profile';
            setFeedback({ message: msg, severity: 'error' });
            return;
          }
        }
      }

      const persistedRoles: TargetRoleItem[] = [];
      let hadError: string | null = null;
      for (const r of newRoles) {
        if (r.id && r.id.includes('-')) {
          try {
            const updated = await searchRolesService.updateProfile(r.id, r);
            persistedRoles.push(toFrontendTargetRole(updated));
          } catch (err) {
            hadError = err instanceof Error ? err.message : 'Failed to update target role';
            persistedRoles.push(r);
          }
        } else {
          try {
            const created = await searchRolesService.createProfile(r);
            persistedRoles.push(toFrontendTargetRole(created));
          } catch (err) {
            hadError = err instanceof Error ? err.message : 'Failed to create target role';
          }
        }
      }

      setProfile((prev) => ({
        ...prev,
        targetRoles: persistedRoles,
      }));
      if (hadError) {
        setFeedback({ message: hadError, severity: 'error' });
      } else {
        setFeedback({ message: 'Target search slots saved', severity: 'success' });
      }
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

          {/* OpenRouter Daily / Monthly / Yearly / All-Time Token Usage */}
          <TokenUsageSection
            usage={tokenUsage}
            loading={loadingUsage}
            expanded={expandedSections.usage}
            onToggle={() => toggleSection('usage')}
            onRefresh={() => void fetchTokenUsage(false)}
            onUnlockBudget={handleUnlockBudget}
            unlocking={unlockingBudget}
            onToggleFreeOnly={handleToggleFreeOnly}
            togglingFreeOnly={togglingFreeOnly}
          />

          {/* 4-Slot Resumes Hub */}
          <ResumeStrategyHub
            resumes={profile.resumes}
            expanded={expandedSections.resumes}
            onToggle={() => toggleSection('resumes')}
            onUpdateResume={handleUpdateResume}
            onClearResume={handleClearResume}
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
      <NotificationSnackbar
        open={Boolean(feedback)}
        message={feedback?.message ?? ''}
        severity={feedback?.severity ?? 'info'}
        onClose={() => setFeedback(null)}
      />
    </AppLayout>
  );
}
