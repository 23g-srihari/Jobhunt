import { Box, Typography, Paper, Avatar, alpha, Tooltip, IconButton } from '@mui/material';
import OpenInNewIcon from '@mui/icons-material/OpenInNew';
import MoreVertIcon from '@mui/icons-material/MoreVert';
import { useNavigate } from 'react-router-dom';
import { Job } from '@/types/job';
import { getStatusConfig, getScoreColor } from '@/constants/jobs';
import { PipelineProgress } from './PipelineProgress';

interface JobCardListProps {
  job: Job;
  onMenuOpen: (event: React.MouseEvent<HTMLElement>, job: Job) => void;
}

export const JobCardList = ({ job, onMenuOpen }: JobCardListProps) => {
  const navigate = useNavigate();
  const statusInfo = getStatusConfig(job.status);

  return (
    <Paper
      onClick={() => navigate(`/job-description?id=${encodeURIComponent(job.id)}`)}
      sx={{
        p: 2,
        borderRadius: 2.5,
        backgroundColor: '#0A0A0A',
        border: '1px solid #262626',
        cursor: 'pointer',
        transition: 'all 0.15s ease',
        position: 'relative',
        overflow: 'hidden',
        '&:hover': {
          borderColor: '#404040',
          backgroundColor: '#0F0F0F',
          transform: 'translateY(-1px)',
          boxShadow: '0 4px 16px rgba(0,0,0,0.3)',
          '& .job-actions': { opacity: 1 },
        },
        '&:before':
          job.status !== 'TAILORED'
            ? {
                content: '""',
                position: 'absolute',
                left: 0,
                top: 0,
                bottom: 0,
                width: 3,
                backgroundColor: statusInfo.color,
              }
            : {},
      }}
    >
      <Box sx={{ display: 'flex', alignItems: 'center', gap: { xs: 1.5, sm: 2 }, pl: job.status !== 'TAILORED' ? 1 : 0 }}>
        <Avatar
          sx={{
            width: { xs: 36, sm: 44 },
            height: { xs: 36, sm: 44 },
            fontSize: { xs: '0.75rem', sm: '0.85rem' },
            fontWeight: 700,
            backgroundColor: alpha('#FF4D00', 0.12),
            color: '#FF4D00',
            border: '1px solid',
            borderColor: alpha('#FF4D00', 0.25),
            flexShrink: 0,
          }}
        >
          {job.company.substring(0, 2).toUpperCase()}
        </Avatar>

        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.25 }}>
            <Typography variant="body1" sx={{ fontWeight: 600, fontSize: { xs: '0.8rem', sm: '0.9rem' }, lineHeight: 1.2, color: '#fff' }}>
              {job.title}
            </Typography>
            {job.sourceUrl && (
              <Tooltip title="Open posting">
                <IconButton
                  size="small"
                  onClick={(e) => {
                    e.stopPropagation();
                    window.open(job.sourceUrl, '_blank');
                  }}
                  sx={{ color: 'text.secondary', p: 0.25, display: { xs: 'none', sm: 'flex' } }}
                >
                  <OpenInNewIcon sx={{ fontSize: 14 }} />
                </IconButton>
              </Tooltip>
            )}
          </Box>
          <Typography variant="caption" sx={{ color: 'text.secondary', fontSize: '0.78rem' }}>
            {job.company} • {job.location || 'Remote'}
          </Typography>
          <PipelineProgress currentStatus={job.status} />
        </Box>

        <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 0.25, flexShrink: 0 }}>
          <Box
            sx={{
              px: 1.25,
              py: 0.5,
              borderRadius: 1.5,
              backgroundColor: alpha(getScoreColor(job.matchScore), 0.12),
            }}
          >
            <Typography
              sx={{
                fontWeight: 700,
                fontSize: '0.85rem',
                color: getScoreColor(job.matchScore),
              }}
            >
              {job.matchScore}%
            </Typography>
          </Box>
          {job.accuracyScore && (
            <Typography variant="caption" sx={{ fontSize: '0.6rem', color: getScoreColor(job.accuracyScore) }}>
              {job.accuracyScore}% acc
            </Typography>
          )}
        </Box>

        <Box className="job-actions" sx={{ opacity: { xs: 1, sm: 0 }, transition: 'opacity 0.15s ease', flexShrink: 0 }}>
          <IconButton
            size="small"
            onClick={(e) => onMenuOpen(e, job)}
            sx={{ color: 'text.secondary', '&:hover': { color: '#FFFFFF' } }}
          >
            <MoreVertIcon sx={{ fontSize: 18 }} />
          </IconButton>
        </Box>
      </Box>
    </Paper>
  );
};
