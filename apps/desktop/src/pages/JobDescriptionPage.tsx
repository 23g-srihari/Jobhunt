import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Box,
  Typography,
  Button,
  Tabs,
  Tab,
  Snackbar,
  Alert,
  CircularProgress,
} from '@mui/material';
import DescriptionIcon from '@mui/icons-material/Description';
import TimelineIcon from '@mui/icons-material/Timeline';
import SendIcon from '@mui/icons-material/Send';
import PsychologyIcon from '@mui/icons-material/Psychology';
import StarIcon from '@mui/icons-material/Star';
import { useNavigate, useSearchParams } from 'react-router-dom';
import AppLayout from '@/components/layout/AppLayout';
import { Activity, Job, JobStatus, Referral } from '@/types/job';
import { getStatusConfig } from '@/constants/jobs';
import {
  collectionService,
  LogEventItem,
  mapDetailToJob,
  matchingService,
  profileService,
} from '@/services';
import {
  JobHeader,
  JobDescriptionTab,
  ActivityTimelineTab,
  ReferralsTab,
  InterviewPrepTab,
  DetailsTab,
} from '@/components/job-description';

function formatLogTimestamp(iso?: string): string {
  if (!iso) return 'Unknown time';
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleString();
}

export default function JobDescriptionPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const jobId = searchParams.get('id');

  const [job, setJob] = useState<Job | null>(null);
  const [loading, setLoading] = useState(Boolean(jobId));
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<JobStatus>('TAILORED');
  const [notes, setNotes] = useState('');
  const [savingNotes, setSavingNotes] = useState(false);
  const [activeTab, setActiveTab] = useState(0);
  const [recentLogs, setRecentLogs] = useState<LogEventItem[]>([]);
  const [candidateName, setCandidateName] = useState('');
  const [referrals, setReferrals] = useState<Referral[]>([]);
  const [selectedReferral, setSelectedReferral] = useState<Referral | null>(null);
  const [toast, setToast] = useState<{ open: boolean; message: string; severity: 'success' | 'error' }>({
    open: false,
    message: '',
    severity: 'success',
  });

  const loadJobData = useCallback(async (id: string) => {
    setLoading(true);
    setError(null);
    try {
      const [detail, logsRes, profileRes] = await Promise.all([
        matchingService.getApprovedJobDetail(id),
        collectionService.getRecentLogs(25).catch(() => []),
        profileService.getProfile().catch(() => null),
      ]);
      const mapped = mapDetailToJob(detail);
      setJob(mapped);
      setStatus(mapped.status);
      setNotes(mapped.notes || '');
      setReferrals(mapped.referrals || []);
      setSelectedReferral(mapped.referrals?.[0] || null);
      setRecentLogs(logsRes);
      if (profileRes?.full_name) {
        setCandidateName(profileRes.full_name);
      }
    } catch (err) {
      setJob(null);
      setError(err instanceof Error ? err.message : 'Failed to load job details');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      setLoading(false);
      setError(null);
      return;
    }
    void loadJobData(jobId);
  }, [jobId, loadJobData]);

  const activities = useMemo<Activity[]>(() => {
    if (!job) return [];
    const items: Activity[] = [];

    if (job.collectedAt) {
      items.push({
        id: 'job-discovered',
        type: 'applied',
        title: `Job Indexed (${(job.source || 'linkedin').toUpperCase()})`,
        date: formatLogTimestamp(job.collectedAt),
        description: `Collected ${job.title} at ${job.company} and stored in SQLite.`,
        color: '#3B82F6',
      });
    }

    if (job.createdAt) {
      items.push({
        id: 'job-evaluated',
        type: 'status_change',
        title: `AI Fit Evaluation Completed (${job.matchScore}%)`,
        date: formatLogTimestamp(job.createdAt),
        description: `Matched against "${job.matchedResumeName || 'Primary Resume'}". Default stage set to Tailored.`,
        color: '#22C55E',
      });
    }

    if (job.referral_pitch || (job.interviewPrepTopics && job.interviewPrepTopics.length > 0)) {
      items.push({
        id: 'job-tailored',
        type: 'note_added',
        title: 'Tailored Pitch & Interview Kit Ready',
        date: formatLogTimestamp(job.createdAt),
        description: `${job.interviewRounds?.length || 0} interview round(s) and outreach pitch generated.`,
        color: '#FF4D00',
      });
    }

    if (job.appliedDate || job.status !== 'TAILORED') {
      const stageCfg = getStatusConfig(job.status);
      items.push({
        id: 'job-stage',
        type: 'interview',
        title: `Pipeline Stage: ${stageCfg.label}`,
        date: formatLogTimestamp(job.appliedDate || job.createdAt),
        description:
          job.appliedDate
            ? `Manual pipeline status updated (applied ${formatLogTimestamp(job.appliedDate)}).`
            : `Manual pipeline status updated to ${stageCfg.label}.`,
        color: stageCfg.color,
      });
    }

    for (const [idx, log] of recentLogs.slice(0, 8).entries()) {
      const lvl = log.level.toUpperCase();
      items.push({
        id: `log-${idx}-${log.timestamp}`,
        type: lvl === 'ERROR' || lvl === 'WARNING' ? 'email' : 'note_added',
        title: `${log.source} • ${lvl}`,
        date: formatLogTimestamp(log.timestamp),
        description: log.message,
        color: lvl === 'ERROR' ? '#EF4444' : lvl === 'WARNING' ? '#F59E0B' : '#6B7280',
      });
    }

    return items;
  }, [job, recentLogs]);

  const handleReferralAction = (referral: Referral, action: 'linkedin' | 'email') => {
    if (action === 'linkedin' && job?.sourceUrl) {
      window.open(job.sourceUrl, '_blank');
    } else if (action === 'email' && referral.email) {
      window.location.href = `mailto:${referral.email}?subject=Referral Request - ${job?.company}`;
    }
  };

  const handleUpdateReferralStatus = (referralId: string, referralStatus: Referral['status']) => {
    setReferrals((prev) =>
      prev.map((r) => (r.id === referralId ? { ...r, status: referralStatus } : r))
    );
  };

  const handleSaveNotes = async () => {
    if (!job) return;
    setSavingNotes(true);
    try {
      const saved = await matchingService.updateJobNotes(job.id, notes);
      setJob({ ...job, notes: saved.user_notes });
      setToast({ open: true, message: 'Notes saved to database.', severity: 'success' });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to save notes';
      setToast({ open: true, message: msg, severity: 'error' });
    } finally {
      setSavingNotes(false);
    }
  };

  const handleStatusChange = async (newStatus: string) => {
    if (!job) return;
    const targetStage = newStatus as JobStatus;
    try {
      const updated = await matchingService.updateJobStage(job.id, targetStage);
      setStatus(updated.pipeline_stage);
      setJob({
        ...job,
        status: updated.pipeline_stage,
        appliedDate: updated.applied_at || undefined,
      });
      setToast({
        open: true,
        message: `Stage updated to ${getStatusConfig(updated.pipeline_stage).label}`,
        severity: 'success',
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to update stage';
      setToast({ open: true, message: msg, severity: 'error' });
    }
  };

  return (
    <AppLayout onRefresh={jobId ? () => void loadJobData(jobId) : undefined} isLoading={loading}>
      {loading ? (
        <Box sx={{ p: 8, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2 }}>
          <CircularProgress size={32} sx={{ color: '#FF4D00' }} />
          <Typography variant="body2" color="text.secondary">
            Loading job intelligence...
          </Typography>
        </Box>
      ) : !job ? (
        <Box sx={{ p: 6, textAlign: 'center' }}>
          <Typography variant="h6" color="text.secondary" sx={{ mb: 2 }}>
            {error ? 'Failed to load job' : jobId ? 'Job not found' : 'No job selected'}
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
            {error || 'Select a job from the Jobs page to view its details, rationale, outreach pitch, and interview prep.'}
          </Typography>
          <Box sx={{ display: 'flex', justifyContent: 'center', gap: 1.5 }}>
            {error && jobId && (
              <Button
                variant="outlined"
                onClick={() => void loadJobData(jobId)}
                sx={{ borderColor: '#3B82F6', color: '#3B82F6' }}
              >
                Retry
              </Button>
            )}
            <Button
              variant="outlined"
              onClick={() => navigate('/jobs')}
              sx={{ borderColor: '#FF4D00', color: '#FF4D00' }}
            >
              Back to Jobs
            </Button>
          </Box>
        </Box>
      ) : (
        <Box sx={{ width: '100%', maxWidth: '100%', overflowX: 'hidden', boxSizing: 'border-box' }}>
          <JobHeader job={job} status={status} />

          {/* Tabs Navigation */}
          <Box sx={{ borderBottom: '1px solid', borderColor: '#262626', mb: 2 }}>
            <Tabs
              value={activeTab}
              onChange={(_, v) => setActiveTab(v)}
              variant="scrollable"
              scrollButtons="auto"
              sx={{ minHeight: 40 }}
            >
              <Tab
                icon={<DescriptionIcon sx={{ fontSize: 16 }} />}
                iconPosition="start"
                label="AI RATIONALE & JD"
                sx={{ minHeight: 40, fontSize: '0.75rem', fontWeight: 700, letterSpacing: '0.05em' }}
              />
              <Tab
                icon={<TimelineIcon sx={{ fontSize: 16 }} />}
                iconPosition="start"
                label="SWEEP LOGS"
                sx={{ minHeight: 40, fontSize: '0.75rem', fontWeight: 700, letterSpacing: '0.05em' }}
              />
              <Tab
                icon={<SendIcon sx={{ fontSize: 16 }} />}
                iconPosition="start"
                label="OUTREACH PITCH"
                sx={{ minHeight: 40, fontSize: '0.75rem', fontWeight: 700, letterSpacing: '0.05em' }}
              />
              <Tab
                icon={<PsychologyIcon sx={{ fontSize: 16 }} />}
                iconPosition="start"
                label="INTERVIEW TOPICS"
                sx={{ minHeight: 40, fontSize: '0.75rem', fontWeight: 700, letterSpacing: '0.05em' }}
              />
              <Tab
                icon={<StarIcon sx={{ fontSize: 16 }} />}
                iconPosition="start"
                label="DETAILS"
                sx={{ minHeight: 40, fontSize: '0.75rem', fontWeight: 700, letterSpacing: '0.05em' }}
              />
            </Tabs>
          </Box>

          {/* Tab Content Areas */}
          <Box sx={{ mt: 3 }}>
            {activeTab === 0 && <JobDescriptionTab job={job} />}
            {activeTab === 1 && <ActivityTimelineTab activities={activities} />}
            {activeTab === 2 && (
              <ReferralsTab
                job={job}
                referrals={referrals}
                selectedReferral={selectedReferral}
                candidateName={candidateName}
                onSelectReferral={setSelectedReferral}
                onUpdateReferralStatus={handleUpdateReferralStatus}
                onAction={handleReferralAction}
              />
            )}
            {activeTab === 3 && (
              <InterviewPrepTab
                job={job}
                notes={notes}
                savingNotes={savingNotes}
                onNotesChange={setNotes}
                onSaveNotes={handleSaveNotes}
              />
            )}
            {activeTab === 4 && (
              <DetailsTab job={job} status={status} onStatusChange={handleStatusChange} />
            )}
          </Box>
        </Box>
      )}

      <Snackbar
        open={toast.open}
        autoHideDuration={3000}
        onClose={() => setToast((prev) => ({ ...prev, open: false }))}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      >
        <Alert
          onClose={() => setToast((prev) => ({ ...prev, open: false }))}
          severity={toast.severity}
          variant="filled"
          sx={{ width: '100%' }}
        >
          {toast.message}
        </Alert>
      </Snackbar>
    </AppLayout>
  );
}
