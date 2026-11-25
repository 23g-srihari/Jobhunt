import { useState, useCallback, useEffect } from 'react';
import { Box, useTheme } from '@mui/material';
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

  // In development mode, dynamically load local mock profile if available without bundling it into production commits
  useEffect(() => {
    if (import.meta.env.DEV) {
      import('@/mocks/devProfile')
        .then((mod) => {
          if (mod?.DEV_MOCK_PROFILE) {
            setProfile(mod.DEV_MOCK_PROFILE);
          }
        })
        .catch(() => {
          // No local mock found; uses pristine INITIAL_PROFILE
        });
    }
  }, []);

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

  // Header Identity update
  const handleUpdateIdentity = useCallback((updated: Partial<CandidateProfileData>) => {
    setProfile((prev) => ({ ...prev, ...updated }));
  }, []);

  // 4-Slot Resumes update
  const handleUpdateResume = useCallback((slot: number, updated: Partial<ResumeSlotItem>) => {
    setProfile((prev) => ({
      ...prev,
      resumes: prev.resumes.map((r) => (r.slot === slot ? { ...r, ...updated } : r)),
    }));
  }, []);

  const handleClearResume = useCallback((slot: number) => {
    setProfile((prev) => ({
      ...prev,
      resumes: prev.resumes.map((r) =>
        r.slot === slot
          ? {
              slot,
              customName: `Resume Slot ${slot}`,
              yearsOfExperience: 2.0,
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

  // Target Roles & Locations (Bento grid)
  const handleRolesChange = useCallback((newRoles: TargetRoleItem[]) => {
    setProfile((prev) => ({
      ...prev,
      targetRoles: newRoles,
    }));
  }, []);

  // Experience Handlers
  const handleExperiencesChange = useCallback((newExperiences: ExperienceItem[]) => {
    setProfile((prev) => ({
      ...prev,
      experiences: newExperiences,
    }));
  }, []);

  // Education Handlers
  const handleEducationChange = useCallback((newEducation: EducationItem[]) => {
    setProfile((prev) => ({
      ...prev,
      education: newEducation,
    }));
  }, []);

  return (
    <AppLayout>
      <BlueprintGrid>
        <Box sx={{ p: { xs: 2, md: 4 }, maxWidth: 1200, mx: 'auto', position: 'relative', zIndex: 2 }}>
          {/* Profile Header (Clean avatar box, inline editable name, zero ceremonial title text) */}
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
    </AppLayout>
  );
}
