import { Box, Tooltip } from '@mui/material';
import { JOB_STATUSES } from '@/constants/jobs';

interface PipelineProgressProps {
  currentStatus: string;
}

export const PipelineProgress = ({ currentStatus }: PipelineProgressProps) => {
  const statusKeys = Object.keys(JOB_STATUSES);
  const currentIndex = statusKeys.indexOf(currentStatus);

  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.25, mt: 1 }}>
      {statusKeys.map((step, index) => {
        const item = JOB_STATUSES[step as keyof typeof JOB_STATUSES];
        const isCompleted = index <= currentIndex;
        return (
          <Tooltip key={step} title={item?.label ?? step}>
            <Box
              sx={{
                width: { xs: 16, sm: 20 },
                height: 4,
                borderRadius: 1,
                backgroundColor: isCompleted ? item?.color : '#262626',
                transition: 'all 0.2s ease',
              }}
            />
          </Tooltip>
        );
      })}
    </Box>
  );
};
