import { Box, Typography, Paper, Avatar, alpha, IconButton, Chip } from '@mui/material';
import MoreVertIcon from '@mui/icons-material/MoreVert';
import LocationOnIcon from '@mui/icons-material/LocationOn';
import { useNavigate } from 'react-router-dom';
import { Job } from '@/types/job';
import { getStatusConfig, getScoreColor } from '@/constants/jobs';

interface JobCardGridProps {
  job: Job;
  onMenuOpen: (event: React.MouseEvent<HTMLElement>, job: Job) => void;
}

export const JobCardGrid = ({ job, onMenuOpen }: JobCardGridProps) => {
  const navigate = useNavigate();
  const statusInfo = getStatusConfig(job.status);

  return (
    <Paper
      onClick={() => navigate(`/job-description?id=${encodeURIComponent(job.id)}`)}
      sx={{
        p: { xs: 1.5, sm: 2 },
        borderRadius: { xs: 2, sm: 3 },
        backgroundColor: '#0A0A0A',
        border: '1px solid',
        borderColor: '#262626',
        cursor: 'pointer',
        transition: 'all 0.15s ease',
        position: 'relative',
        overflow: 'hidden',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        '&:hover': {
          borderColor: '#404040',
          backgroundColor: '#0F0F0F',
          transform: 'translateY(-2px)',
          boxShadow: '0 8px 24px rgba(0,0,0,0.4)',
        },
      }}
    >
      <Box>
        <Box sx={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', mb: 1 }}>
          <Avatar
            sx={{
              width: { xs: 40, sm: 48 },
              height: { xs: 40, sm: 48 },
              fontSize: '0.8rem',
              fontWeight: 700,
              backgroundColor: alpha('#FF4D00', 0.12),
              color: '#FF4D00',
              border: '1px solid',
              borderColor: alpha('#FF4D00', 0.25),
            }}
          >
            {job.company.substring(0, 2).toUpperCase()}
          </Avatar>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
            <Chip
              label={`${job.matchScore}%`}
              size="small"
              sx={{
                height: { xs: 20, sm: 24 },
                fontSize: { xs: '0.65rem', sm: '0.75rem' },
                fontWeight: 700,
                backgroundColor: alpha(getScoreColor(job.matchScore), 0.15),
                color: getScoreColor(job.matchScore),
              }}
            />
            <IconButton
              size="small"
              onClick={(e) => {
                e.stopPropagation();
                onMenuOpen(e, job);
              }}
              sx={{ color: 'text.secondary', p: 0.5 }}
            >
              <MoreVertIcon sx={{ fontSize: 16 }} />
            </IconButton>
          </Box>
        </Box>

        <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.25, fontSize: { xs: '0.85rem', sm: '0.9rem' }, color: '#fff' }}>
          {job.title}
        </Typography>
        <Typography variant="caption" sx={{ color: 'text.secondary', fontSize: { xs: '0.7rem', sm: '0.78rem' } }}>
          {job.company}
        </Typography>
      </Box>

      {/* Bottom Row: Location (Left) & Status (Right) */}
      <Box sx={{ mt: 1.5, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, minWidth: 0 }}>
          {job.location && (
            <>
              <LocationOnIcon sx={{ fontSize: 12, color: 'text.secondary', flexShrink: 0 }} />
              <Typography
                variant="caption"
                sx={{
                  color: 'text.secondary',
                  fontSize: '0.68rem',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }}
              >
                {job.location}
              </Typography>
            </>
          )}
        </Box>

        <Chip
          label={statusInfo.label}
          size="small"
          sx={{
            height: 20,
            fontSize: '0.6rem',
            fontWeight: 600,
            backgroundColor: alpha(statusInfo.color, 0.1),
            color: statusInfo.color,
            flexShrink: 0,
          }}
        />
      </Box>
    </Paper>
  );
};
