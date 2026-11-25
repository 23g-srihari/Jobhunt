import { Box, Typography } from '@mui/material';
import AppLayout from '@/components/layout/AppLayout';

export default function JobsPage() {
  return (
    <AppLayout>
      <Box sx={{ maxWidth: 1400, mx: 'auto' }}>
        <Typography
          variant="h1"
          sx={{
            fontSize: '1.5rem',
            color: '#FFFFFF',
            letterSpacing: '0.05em',
            mb: 1,
          }}
        >
          DISCOVERED JOBS
        </Typography>
        <Typography
          sx={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: '0.8rem',
            color: '#888888',
          }}
        >
          Discovered opportunities from LinkedIn, Indeed, and Naukri.
        </Typography>
      </Box>
    </AppLayout>
  );
}
