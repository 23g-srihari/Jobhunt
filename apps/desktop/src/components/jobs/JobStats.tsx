import { Box, Typography, ToggleButtonGroup, ToggleButton, alpha, Chip } from '@mui/material';
import GridViewIcon from '@mui/icons-material/GridView';
import ViewListIcon from '@mui/icons-material/ViewList';
import { JOB_STATUSES } from '@/constants/jobs';
import { JobStatus } from '@/types/job';

interface JobStatsProps {
  totalJobs: number;
  appliedCount: number;
  filteredCount: number;
  viewMode: 'list' | 'grid';
  onViewModeChange: (mode: 'list' | 'grid') => void;
  statusFilter: string;
  onStatusFilterChange: (status: string) => void;
  stats: Record<JobStatus, number>;
}

export const JobStats = ({
  totalJobs,
  appliedCount,
  filteredCount,
  viewMode,
  onViewModeChange,
  statusFilter,
  onStatusFilterChange,
  stats,
}: JobStatsProps) => {
  return (
    <>
      {/* Header */}
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2, flexWrap: 'wrap', gap: 1.5 }}>
        <Box>
          <Typography variant="h5" sx={{ fontWeight: 700, mb: 0.25, fontSize: { xs: '1.2rem', sm: '1.4rem', md: '1.6rem' }, letterSpacing: '-0.02em', color: '#fff' }}>
            Jobs
          </Typography>
          <Typography variant="body2" sx={{ color: 'text.secondary', fontSize: { xs: '0.7rem', sm: '0.75rem' } }}>
            {totalJobs} jobs • {appliedCount} applied
          </Typography>
        </Box>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
          <Typography variant="body2" sx={{ fontSize: '0.75rem', color: 'text.secondary' }}>
            Showing <Box component="span" sx={{ color: '#FFFFFF', fontWeight: 600 }}>{filteredCount}</Box>/{totalJobs}
          </Typography>
          <ToggleButtonGroup
            value={viewMode}
            exclusive
            onChange={(_, v) => v && onViewModeChange(v)}
            size="small"
            sx={{
              backgroundColor: '#0A0A0A',
              border: '1px solid #262626',
              borderRadius: 2,
              '& .MuiToggleButton-root': {
                color: 'text.secondary',
                px: 1.5,
                py: 0.5,
                '&.Mui-selected': {
                  backgroundColor: alpha('#FFFFFF', 0.1),
                  color: '#FFFFFF',
                },
              },
            }}
          >
            <ToggleButton value="list">
              <ViewListIcon sx={{ fontSize: 18 }} />
            </ToggleButton>
            <ToggleButton value="grid">
              <GridViewIcon sx={{ fontSize: 18 }} />
            </ToggleButton>
          </ToggleButtonGroup>
        </Box>
      </Box>

      {/* Quick Stats Row */}
      <Box sx={{ display: 'flex', gap: 0.75, mb: 2, overflowX: 'auto', pb: 1, '&::-webkit-scrollbar': { height: 0 } }}>
        {(Object.keys(JOB_STATUSES) as JobStatus[]).map((key) => {
          const info = JOB_STATUSES[key];
          const active = statusFilter === key;
          const count = stats[key] ?? 0;
          return (
            <Chip
              key={key}
              label={`${info.label} ${count}`}
              onClick={() => onStatusFilterChange(active ? 'all' : key)}
              sx={{
                height: { xs: 26, sm: 28 },
                fontSize: '0.68rem',
                fontWeight: active ? 600 : 400,
                backgroundColor: active ? alpha(info.color, 0.15) : 'transparent',
                color: active ? info.color : 'text.secondary',
                border: '1px solid',
                borderColor: active ? alpha(info.color, 0.45) : '#262626',
                cursor: 'pointer',
                flexShrink: 0,
                px: 1,
              }}
            />
          );
        })}
      </Box>
    </>
  );
};
