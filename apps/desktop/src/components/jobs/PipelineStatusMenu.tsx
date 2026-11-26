import { Box, Typography, Menu, MenuItem, ListItemIcon, ListItemText } from '@mui/material';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import EditIcon from '@mui/icons-material/Edit';
import { useNavigate } from 'react-router-dom';
import { Job, JobStatus } from '@/types/job';
import { JOB_STATUSES } from '@/constants/jobs';

interface PipelineStatusMenuProps {
  anchorEl: HTMLElement | null;
  onClose: () => void;
  selectedJob: Job | null;
  onStatusChange: (status: JobStatus) => void;
}

export const PipelineStatusMenu = ({
  anchorEl,
  onClose,
  selectedJob,
  onStatusChange,
}: PipelineStatusMenuProps) => {
  const navigate = useNavigate();

  return (
    <Menu
      anchorEl={anchorEl}
      open={Boolean(anchorEl)}
      onClose={onClose}
      transformOrigin={{ horizontal: 'right', vertical: 'top' }}
      anchorOrigin={{ horizontal: 'right', vertical: 'bottom' }}
      slotProps={{
        paper: {
          sx: {
            backgroundColor: '#0F0F0F',
            border: '1px solid #262626',
            minWidth: 180,
            borderRadius: 2,
          },
        },
      }}
    >
      <Box sx={{ px: 2, py: 1 }}>
        <Typography
          variant="caption"
          sx={{
            fontSize: '0.65rem',
            textTransform: 'uppercase',
            letterSpacing: '0.05em',
            color: 'text.secondary',
          }}
        >
          Change Status
        </Typography>
      </Box>

      {Object.entries(JOB_STATUSES).map(([key, status]) => (
        <MenuItem
          key={key}
          onClick={() => {
            onStatusChange(key as JobStatus);
            onClose();
          }}
          sx={{
            py: 0.75,
            fontSize: '0.85rem',
            '&:hover': { backgroundColor: 'rgba(255, 77, 0, 0.08)' },
          }}
        >
          <ListItemIcon>
            <Box sx={{ width: 8, height: 8, borderRadius: '50%', backgroundColor: status.color }} />
          </ListItemIcon>
          <ListItemText sx={{ '& .MuiTypography-root': { fontSize: '0.82rem', color: '#fff' } }}>
            {status.label}
          </ListItemText>
          {selectedJob?.status === key && (
            <CheckCircleIcon sx={{ fontSize: 16, color: status.color }} />
          )}
        </MenuItem>
      ))}

      <Box sx={{ px: 1, py: 0.5, mt: 0.5, borderTop: '1px solid #262626' }}>
        <MenuItem
          onClick={() => {
            if (selectedJob) navigate(`/job-description?id=${encodeURIComponent(selectedJob.id)}`);
            onClose();
          }}
          sx={{
            borderRadius: 1,
            py: 0.75,
            '&:hover': { backgroundColor: 'rgba(255, 77, 0, 0.08)' },
          }}
        >
          <ListItemIcon>
            <EditIcon sx={{ fontSize: 16, color: '#FF4D00' }} />
          </ListItemIcon>
          <ListItemText sx={{ '& .MuiTypography-root': { fontSize: '0.82rem', color: '#FF4D00', fontWeight: 600 } }}>
            View Details
          </ListItemText>
        </MenuItem>
      </Box>
    </Menu>
  );
};
