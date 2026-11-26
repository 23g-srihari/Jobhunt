import { useState } from 'react';
import { Box, Typography, Button, Paper, TextField } from '@mui/material';
import ContentCopyIcon from '@mui/icons-material/ContentCopy';
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome';
import { Job, Referral } from '@/types/job';

interface ReferralsTabProps {
  job: Job;
  referrals: Referral[];
  selectedReferral: Referral | null;
  candidateName?: string;
  onSelectReferral?: (referral: Referral | null) => void;
  onUpdateReferralStatus?: (referralId: string, status: Referral['status']) => void;
  onAction?: (referral: Referral, action: 'linkedin' | 'email') => void;
}

export const ReferralsTab = ({
  job,
  referrals,
  selectedReferral,
  candidateName,
}: ReferralsTabProps) => {
  const sortedReferrals = [...referrals].sort((a, b) => a.priority - b.priority);
  const activeReferral = selectedReferral || sortedReferrals[0] || null;

  const [copied, setCopied] = useState(false);

  const contactName = activeReferral ? activeReferral.name : `${job.company} Hiring Team`;
  const skillsList = job.requiredSkills?.slice(0, 3).join(', ') || 'distributed systems and software engineering';
  const signOffName = candidateName?.trim() || 'Candidate';

  const getMessageContent = () => {
    if (job.referral_pitch && job.referral_pitch.trim().length > 0) {
      return job.referral_pitch;
    }
    return `Hi ${contactName},\n\nI am reaching out regarding the ${job.title} role at ${job.company}. My background in ${skillsList} aligns closely with the position.\n\nIf you are open to referring or connecting me with the hiring team, I would greatly appreciate it. Posting: ${job.sourceUrl || 'Careers Portal'}\n\nBest regards,\n${signOffName}`;
  };

  const handleCopyMessage = () => {
    navigator.clipboard.writeText(getMessageContent());
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
      <Paper
        sx={{
          p: 3,
          backgroundColor: '#0A0A0A',
          border: '1px solid rgba(255, 77, 0, 0.25)',
          borderRadius: 2,
          backgroundImage: 'linear-gradient(180deg, rgba(255, 77, 0, 0.03) 0%, transparent 100%)',
        }}
      >
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2, flexWrap: 'wrap', gap: 1.5 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
            <AutoAwesomeIcon sx={{ color: '#FF4D00', fontSize: 20 }} />
            <Typography sx={{ fontFamily: "'Chakra Petch', sans-serif", fontWeight: 800, fontSize: '0.95rem', letterSpacing: '0.05em', color: '#fff' }}>
              OUTREACH PITCH COMPOSER
            </Typography>
          </Box>
        </Box>

        <Typography variant="caption" sx={{ color: '#888', display: 'block', mb: 1.5, fontFamily: "'JetBrains Mono', monospace" }}>
          TARGET RECIPIENT: <b style={{ color: '#fff' }}>{contactName}</b> ({job.company})
        </Typography>

        <TextField
          multiline
          rows={7}
          fullWidth
          value={getMessageContent()}
          InputProps={{
            readOnly: true,
          }}
          sx={{
            '& .MuiOutlinedInput-root': {
              backgroundColor: '#050505',
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.82rem',
              color: 'rgba(255,255,255,0.9)',
              borderColor: '#262626',
              lineHeight: 1.7,
            },
          }}
        />

        <Box sx={{ mt: 2.5, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 1.5 }}>
          <Button
            variant="contained"
            startIcon={<ContentCopyIcon sx={{ fontSize: 16 }} />}
            onClick={handleCopyMessage}
            sx={{
              bgcolor: copied ? '#22C55E' : '#FF4D00',
              color: '#000',
              fontWeight: 800,
              fontSize: '0.75rem',
              px: 2.5,
              py: 1.2,
              '&:hover': { bgcolor: copied ? '#22C55E' : '#fff' },
            }}
          >
            {copied ? 'COPIED TO CLIPBOARD!' : 'COPY OUTREACH PITCH'}
          </Button>
        </Box>
      </Paper>
    </Box>
  );
};
