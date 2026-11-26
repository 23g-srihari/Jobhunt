import { Box, Typography, FormControl, Select, MenuItem, Tooltip } from '@mui/material';
import { Job } from '@/types/job';
import { JOB_STATUSES } from '@/constants/jobs';

interface DetailsTabProps {
  job: Job;
  status: string;
  onStatusChange: (status: string) => void;
}

export const DetailsTab = ({ job, status, onStatusChange }: DetailsTabProps) => {
  const statuses = Object.entries(JOB_STATUSES).map(([value, details]) => ({
    value,
    label: details.label,
    color: details.color,
  }));

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
      {/* Status Control */}
      <Box sx={{ p: 2.5, borderRadius: 3, backgroundColor: '#0A0A0A', border: '1px solid #262626' }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 600, mb: 2, fontSize: '0.9rem', color: '#fff' }}>
          Pipeline Status
        </Typography>
        <FormControl fullWidth size="small" sx={{ mb: 2 }}>
          <Select
            value={status}
            onChange={(e) => onStatusChange(e.target.value)}
            sx={{ backgroundColor: '#0F0F0F', fontSize: '0.85rem', color: '#fff' }}
          >
            {statuses.map((opt) => (
              <MenuItem key={opt.value} value={opt.value}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                  <Box sx={{ width: 8, height: 8, borderRadius: '50%', backgroundColor: opt.color }} />
                  {opt.label}
                </Box>
              </MenuItem>
            ))}
          </Select>
        </FormControl>

        {/* Pipeline Visualization */}
        <Box sx={{ display: 'flex', gap: 0.5 }}>
          {statuses.slice(0, 6).map((s, index) => (
            <Tooltip key={s.value} title={s.label}>
              <Box
                sx={{
                  flex: 1,
                  height: 6,
                  borderRadius: 1,
                  backgroundColor: statuses.findIndex((st) => st.value === status) >= index ? s.color : '#262626',
                  transition: 'all 0.3s ease',
                  cursor: 'pointer',
                  '&:hover': { transform: 'scaleY(1.5)' },
                }}
                onClick={() => onStatusChange(s.value)}
              />
            </Tooltip>
          ))}
        </Box>
      </Box>

      {/* Job Details */}
      <Box sx={{ p: 2.5, borderRadius: 3, backgroundColor: '#0A0A0A', border: '1px solid #262626' }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 600, mb: 2, fontSize: '0.9rem', color: '#fff' }}>
          Job Overview &amp; Details
        </Typography>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
            <Typography variant="body2" sx={{ color: 'text.secondary', width: 120, fontSize: '0.8rem' }}>
              Company
            </Typography>
            <Typography variant="body2" sx={{ fontSize: '0.8rem', color: '#fff' }}>
              {job.company}
            </Typography>
          </Box>
          {job.location && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
              <Typography variant="body2" sx={{ color: 'text.secondary', width: 120, fontSize: '0.8rem' }}>
                Location
              </Typography>
              <Typography variant="body2" sx={{ fontSize: '0.8rem', color: '#fff' }}>
                {job.location}
              </Typography>
            </Box>
          )}
          {job.salary && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
              <Typography variant="body2" sx={{ color: 'text.secondary', width: 120, fontSize: '0.8rem' }}>
                Salary
              </Typography>
              <Typography variant="body2" sx={{ fontSize: '0.8rem', color: '#fff' }}>
                {job.salary}
              </Typography>
            </Box>
          )}
          {job.matchedResumeName && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
              <Typography variant="body2" sx={{ color: 'text.secondary', width: 120, fontSize: '0.8rem' }}>
                Matched Resume
              </Typography>
              <Typography variant="body2" sx={{ fontSize: '0.8rem', color: '#fff' }}>
                {job.matchedResumeName}
              </Typography>
            </Box>
          )}
          {job.experienceRequiredRange && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
              <Typography variant="body2" sx={{ color: 'text.secondary', width: 120, fontSize: '0.8rem' }}>
                Experience
              </Typography>
              <Typography variant="body2" sx={{ fontSize: '0.8rem', color: '#fff' }}>
                {job.experienceRequiredRange}
              </Typography>
            </Box>
          )}
          {job.source && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
              <Typography variant="body2" sx={{ color: 'text.secondary', width: 120, fontSize: '0.8rem' }}>
                Source
              </Typography>
              <Typography variant="body2" sx={{ fontSize: '0.8rem', color: '#fff' }}>
                {job.source.toUpperCase()}
              </Typography>
            </Box>
          )}
          {job.postedDate && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
              <Typography variant="body2" sx={{ color: 'text.secondary', width: 120, fontSize: '0.8rem' }}>
                Posted / Indexed
              </Typography>
              <Typography variant="body2" sx={{ fontSize: '0.8rem', color: '#fff' }}>
                {new Date(job.postedDate).toLocaleString()}
              </Typography>
            </Box>
          )}
          {job.appliedDate && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
              <Typography variant="body2" sx={{ color: 'text.secondary', width: 120, fontSize: '0.8rem' }}>
                Applied
              </Typography>
              <Typography variant="body2" sx={{ fontSize: '0.8rem', color: '#fff' }}>
                {new Date(job.appliedDate).toLocaleString()}
              </Typography>
            </Box>
          )}
        </Box>
      </Box>
    </Box>
  );
};
