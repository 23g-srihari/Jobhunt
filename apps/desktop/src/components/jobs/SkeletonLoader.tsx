import { Box, LinearProgress } from '@mui/material';

export const SkeletonLoader = () => (
  <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
    {[1, 2, 3, 4, 5].map((i) => (
      <Box
        key={i}
        sx={{
          p: 2.5,
          borderRadius: 3,
          backgroundColor: '#0A0A0A',
          border: '1px solid #262626',
        }}
      >
        <LinearProgress sx={{ opacity: 0.3, backgroundColor: 'rgba(255, 77, 0, 0.1)', '& .MuiLinearProgress-bar': { backgroundColor: '#FF4D00' } }} />
      </Box>
    ))}
  </Box>
);
