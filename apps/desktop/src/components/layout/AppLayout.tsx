import { useState } from 'react';
import { Box, Drawer, useTheme, useMediaQuery } from '@mui/material';
import TopBar, { TOPBAR_HEIGHT } from './TopBar';
import Sidebar, { NAV_WIDTH } from './Sidebar';

export interface AppLayoutProps {
  children: React.ReactNode;
  onRefresh?: () => void;
  isLoading?: boolean;
}

export default function AppLayout({
  children,
  onRefresh,
  isLoading,
}: AppLayoutProps) {
  const theme = useTheme();
  const isMobile = useMediaQuery(theme.breakpoints.down('md'));
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh', backgroundColor: '#050505' }}>
      {/* TopBar */}
      <TopBar
        onRefresh={onRefresh}
        isLoading={isLoading}
        onMenuClick={() => setMobileOpen(!mobileOpen)}
        showMenuButton={isMobile}
      />

      {/* Sidebar - Desktop Fixed */}
      {!isMobile && <Sidebar />}

      {/* Sidebar - Mobile Drawer */}
      {isMobile && (
        <Drawer
          variant="temporary"
          open={mobileOpen}
          onClose={() => setMobileOpen(false)}
          ModalProps={{ keepMounted: true }}
          sx={{
            display: { xs: 'block', md: 'none' },
            '& .MuiDrawer-paper': {
              width: NAV_WIDTH,
              boxSizing: 'border-box',
              backgroundColor: '#111111',
            },
          }}
        >
          <Sidebar mobile onClose={() => setMobileOpen(false)} />
        </Drawer>
      )}

      {/* Main Content Area */}
      <Box
        component="main"
        sx={{
          flexGrow: 1,
          width: { md: `calc(100% - ${NAV_WIDTH}px)` },
          ml: { md: `${NAV_WIDTH}px` },
          mt: `${TOPBAR_HEIGHT}px`,
          minHeight: `calc(100vh - ${TOPBAR_HEIGHT}px)`,
          backgroundColor: '#050505',
          p: { xs: 2, sm: 3, md: 4 },
        }}
      >
        {children}
      </Box>
    </Box>
  );
}
