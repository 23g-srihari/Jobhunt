import { useEffect, useState } from 'react';
import {
  Box,
  Typography,
  Button,
  Tabs,
  Tab,
  Snackbar,
  Alert,
} from '@mui/material';
import DescriptionIcon from '@mui/icons-material/Description';
import TimelineIcon from '@mui/icons-material/Timeline';
import SendIcon from '@mui/icons-material/Send';
import PsychologyIcon from '@mui/icons-material/Psychology';
import StarIcon from '@mui/icons-material/Star';
import { useNavigate, useSearchParams } from 'react-router-dom';
import AppLayout from '@/components/layout/AppLayout';
import { Job, Referral, JobStatus } from '@/types/job';
import { MOCK_JOBS } from '@/mocks/jobs';
import {
  JobHeader,
  JobDescriptionTab,
  ActivityTimelineTab,
  ReferralsTab,
  InterviewPrepTab,
  DetailsTab,
} from '@/components/job-description';

export default function JobDescriptionPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const jobId = searchParams.get('id');

  const [job, setJob] = useState<Job | null>(null);
  const [status, setStatus] = useState('TAILORED');
  const [notes, setNotes] = useState('');
  const [activeTab, setActiveTab] = useState(0);
  const [referrals, setReferrals] = useState<Referral[]>([]);
  const [selectedReferral, setSelectedReferral] = useState<Referral | null>(null);
  const [toast, setToast] = useState<{ open: boolean; message: string; severity: 'success' | 'error' }>({
    open: false,
    message: '',
    severity: 'success',
  });

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      return;
    }
    const found = MOCK_JOBS.find((j) => j.id === jobId) || null;
    if (found) {
      setJob(found);
      setStatus(found.status);
      setNotes(found.notes || '');
      setReferrals(found.referrals || []);
      setSelectedReferral(found.referrals?.[0] || null);
    } else {
      setJob(null);
    }
  }, [jobId]);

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

  const handleSaveNotes = () => {
    if (job) {
      setJob({ ...job, notes });
    }
    setToast({ open: true, message: 'Notes saved locally.', severity: 'success' });
  };

  const handleStatusChange = (newStatus: string) => {
    setStatus(newStatus);
    if (job) {
      setJob({ ...job, status: newStatus as JobStatus });
    }
    setToast({ open: true, message: `Stage updated to ${newStatus}`, severity: 'success' });
  };

  return (
    <AppLayout>
      {!job ? (
        <Box sx={{ p: 6, textAlign: 'center' }}>
          <Typography variant="h6" color="text.secondary" sx={{ mb: 2 }}>
            {jobId ? 'Job not found' : 'No job selected'}
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
            Select a job from the Jobs page to view its details, rationale, outreach pitch, and interview prep.
          </Typography>
          <Button
            variant="outlined"
            onClick={() => navigate('/jobs')}
            sx={{ borderColor: '#FF4D00', color: '#FF4D00' }}
          >
            Back to Jobs
          </Button>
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
            {activeTab === 1 && <ActivityTimelineTab />}
            {activeTab === 2 && (
              <ReferralsTab
                job={job}
                referrals={referrals}
                selectedReferral={selectedReferral}
                onSelectReferral={setSelectedReferral}
                onUpdateReferralStatus={handleUpdateReferralStatus}
                onAction={handleReferralAction}
              />
            )}
            {activeTab === 3 && (
              <InterviewPrepTab
                job={job}
                notes={notes}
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
