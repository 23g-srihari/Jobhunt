import { Box, Typography, Button, Avatar, alpha, Stack, Divider, Tooltip, IconButton } from '@mui/material';
import ArrowBackIcon from '@mui/icons-material/ArrowBack';
import OpenInNewIcon from '@mui/icons-material/OpenInNew';
import LocationOnIcon from '@mui/icons-material/LocationOn';
import { useNavigate } from 'react-router-dom';
import { Job } from '@/types/job';
import { getStatusConfig } from '@/constants/jobs';

interface JobHeaderProps {
  job: Job;
  status: string;
}

export const JobHeader = ({ job, status }: JobHeaderProps) => {
  const navigate = useNavigate();
  const ACCENT = '#FF4D00';
  const statusInfo = getStatusConfig(status);

  return (
    <Box sx={{ mb: 4 }}>
      {/* Back Button */}
      <Button
        startIcon={<ArrowBackIcon />}
        onClick={() => navigate('/jobs')}
        sx={{
          mb: 3,
          color: 'text.secondary',
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: '0.75rem',
          fontWeight: 700,
          '&:hover': { color: '#FFFFFF', backgroundColor: alpha('#FFFFFF', 0.05) },
        }}
      >
        BACK TO JOBS
      </Button>

      {/* Header Card */}
      <Box
        sx={{
          p: 4,
          backgroundColor: '#0A0A0A',
          border: '1px solid #1A1A1A',
          borderLeft: `4px solid ${statusInfo.color}`,
          position: 'relative',
          overflow: 'hidden',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: { xs: 'flex-start', md: 'center' },
          flexDirection: { xs: 'column', md: 'row' },
          gap: 4,
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 3 }}>
          <Avatar
            variant="square"
            sx={{
              width: 64,
              height: 64,
              fontSize: '1.25rem',
              fontWeight: 900,
              backgroundColor: '#000',
              color: ACCENT,
              border: '1px solid',
              borderColor: alpha(ACCENT, 0.3),
              fontFamily: "'JetBrains Mono', monospace",
            }}
          >
            {job.company.substring(0, 2).toUpperCase()}
          </Avatar>

          <Box>
            <Typography
              variant="h4"
              sx={{
                fontWeight: 900,
                mb: 0.5,
                letterSpacing: '-0.02em',
                fontFamily: "'Chakra Petch', sans-serif",
                textTransform: 'uppercase',
                color: '#fff',
                fontSize: { xs: '1.5rem', sm: '2rem' },
              }}
            >
              {job.title}
            </Typography>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
              <Typography variant="body1" sx={{ color: alpha('#fff', 0.6), fontWeight: 600 }}>
                {job.company.toUpperCase()}
              </Typography>
              {job.sourceUrl && (
                <Tooltip title="View Posting">
                  <IconButton
                    size="small"
                    onClick={() => window.open(job.sourceUrl, '_blank')}
                    sx={{ color: 'text.disabled', '&:hover': { color: ACCENT } }}
                  >
                    <OpenInNewIcon sx={{ fontSize: 14 }} />
                  </IconButton>
                </Tooltip>
              )}

              <Divider orientation="vertical" flexItem sx={{ borderColor: 'rgba(255,255,255,0.1)', height: 16, my: 'auto' }} />
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                <LocationOnIcon sx={{ fontSize: 14, color: 'primary.main' }} />
                <Typography variant="caption" sx={{ color: 'text.secondary', fontWeight: 700, letterSpacing: '0.05em' }}>
                  {job.location?.toUpperCase() || 'REMOTE'}
                </Typography>
              </Box>
            </Box>

            <Stack direction="row" spacing={1.5} sx={{ mt: 2 }}>
              <Box sx={{ px: 1.5, py: 0.5, border: '1px solid', borderColor: alpha(statusInfo.color, 0.3), bgcolor: alpha(statusInfo.color, 0.05) }}>
                <Typography sx={{ fontSize: '0.65rem', fontWeight: 900, color: statusInfo.color, letterSpacing: '0.1em' }}>
                  STATUS: {statusInfo.label.toUpperCase()}
                </Typography>
              </Box>
            </Stack>
          </Box>
        </Box>
      </Box>
    </Box>
  );
};
