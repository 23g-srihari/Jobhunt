import { Box, Typography } from '@mui/material';
import AppLayout from '@/components/layout/AppLayout';

export default function DashboardPage() {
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
          MISSION CONTROL
        </Typography>
        <Typography
          sx={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: '0.8rem',
            color: '#888888',
            mb: 4,
          }}
        >
          Base layout shell active. Pure React + Vite navigation verified.
        </Typography>

        <Box
          sx={{
            p: 4,
            border: '1px dashed rgba(255, 77, 0, 0.3)',
            borderRadius: 2,
            backgroundColor: 'rgba(255, 77, 0, 0.02)',
            textAlign: 'center',
          }}
        >
          <Typography
            sx={{
              fontFamily: "'Chakra Petch', sans-serif",
              fontSize: '1.1rem',
              fontWeight: 600,
              color: '#FF4D00',
              mb: 1,
            }}
          >
            STEP 0 SHELL READY (PURE REACT + VITE)
          </Typography>
          <Typography
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.8rem',
              color: 'rgba(255, 255, 255, 0.6)',
            }}
          >
            TopBar, Sidebar, Cyberpunk Dark Palette (#050505), and Chakra Petch fonts loaded.
          </Typography>
        </Box>
      </Box>
    </AppLayout>
  );
}
