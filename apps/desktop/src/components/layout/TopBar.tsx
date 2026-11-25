import { useState } from 'react';
import {
  AppBar,
  Toolbar,
  Box,
  Typography,
  IconButton,
  Avatar,
  CircularProgress,
  Menu,
  MenuItem,
  Divider,
} from '@mui/material';
import MenuIcon from '@mui/icons-material/Menu';
import RefreshIcon from '@mui/icons-material/Refresh';
import FiberManualRecordIcon from '@mui/icons-material/FiberManualRecord';
import { useNavigate } from 'react-router-dom';

export const TOPBAR_HEIGHT = 56;

export interface TopBarProps {
  onRefresh?: () => void;
  isLoading?: boolean;
  onMenuClick?: () => void;
  showMenuButton?: boolean;
}

export default function TopBar({
  onRefresh,
  isLoading,
  onMenuClick,
  showMenuButton,
}: TopBarProps) {
  const navigate = useNavigate();
  const [profileAnchorEl, setProfileAnchorEl] = useState<null | HTMLElement>(null);

  const handleProfileClick = (event: React.MouseEvent<HTMLElement>) => {
    setProfileAnchorEl(event.currentTarget);
  };

  const handleLogout = () => {
    setProfileAnchorEl(null);
    if (typeof window !== 'undefined') {
      localStorage.removeItem('jobhunt_session_token');
    }
    navigate('/dashboard');
  };

  return (
    <AppBar
      position="fixed"
      sx={{
        height: TOPBAR_HEIGHT,
        backgroundColor: 'rgba(5, 5, 5, 0.85)',
        backdropFilter: 'blur(16px)',
        borderBottom: '1px solid rgba(255, 255, 255, 0.06)',
        boxShadow: 'none',
        zIndex: (theme) => theme.zIndex.drawer + 1,
      }}
    >
      <Toolbar sx={{ height: '100%', px: { xs: 2, sm: 3 }, minHeight: 'unset !important' }}>
        {showMenuButton && (
          <IconButton onClick={onMenuClick} sx={{ mr: 2, color: 'rgba(255, 255, 255, 0.6)' }}>
            <MenuIcon />
          </IconButton>
        )}

        {/* Engine Status Indicator */}
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <FiberManualRecordIcon
            sx={{
              fontSize: 10,
              color: '#22C55E',
              animation: 'pulse 2s infinite',
              '@keyframes pulse': {
                '0%, 100%': { opacity: 1 },
                '50%': { opacity: 0.3 },
              },
            }}
          />
          <Typography
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.7rem',
              fontWeight: 700,
              letterSpacing: '0.08em',
              color: 'rgba(255, 255, 255, 0.7)',
            }}
          >
            ENGINE: ACTIVE
          </Typography>
        </Box>

        <Box sx={{ flex: 1 }} />

        {/* Actions */}
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
          {onRefresh && (
            <IconButton
              size="small"
              onClick={onRefresh}
              disabled={isLoading}
              sx={{
                color: 'rgba(255, 255, 255, 0.6)',
                '&:hover': {
                  color: '#FFFFFF',
                  backgroundColor: 'rgba(255, 255, 255, 0.05)',
                },
              }}
            >
              {isLoading ? (
                <CircularProgress size={16} sx={{ color: '#FF4D00' }} />
              ) : (
                <RefreshIcon sx={{ fontSize: 18 }} />
              )}
            </IconButton>
          )}

          <Divider orientation="vertical" flexItem sx={{ height: 20, my: 'auto', borderColor: 'rgba(255, 255, 255, 0.08)' }} />

          {/* User Profile Avatar */}
          <IconButton
            onClick={handleProfileClick}
            size="small"
            sx={{
              p: 0.5,
              border: '1px solid',
              borderColor: profileAnchorEl ? '#FF4D00' : 'rgba(255, 255, 255, 0.12)',
              transition: 'border-color 0.2s',
            }}
          >
            <Avatar
              sx={{
                width: 28,
                height: 28,
                backgroundColor: '#FF4D00',
                color: '#050505',
                fontWeight: 900,
                fontSize: '0.75rem',
                fontFamily: "'JetBrains Mono', monospace",
              }}
            >
              C
            </Avatar>
          </IconButton>
        </Box>

        {/* Profile Menu */}
        <Menu
          anchorEl={profileAnchorEl}
          open={Boolean(profileAnchorEl)}
          onClose={() => setProfileAnchorEl(null)}
          PaperProps={{
            sx: {
              mt: 1.5,
              backgroundColor: '#111111',
              border: '1px solid rgba(255, 255, 255, 0.08)',
              borderRadius: 2,
              minWidth: 180,
              boxShadow: '0 16px 32px rgba(0,0,0,0.8)',
              '& .MuiMenuItem-root': {
                fontSize: '0.85rem',
                py: 1,
                px: 2,
                color: 'rgba(255, 255, 255, 0.7)',
                '&:hover': {
                  backgroundColor: 'rgba(255, 77, 0, 0.08)',
                  color: '#FF4D00',
                },
              },
            },
          }}
          transformOrigin={{ horizontal: 'right', vertical: 'top' }}
          anchorOrigin={{ horizontal: 'right', vertical: 'bottom' }}
        >
          <Box sx={{ px: 2, py: 1.5 }}>
            <Typography variant="body2" sx={{ fontWeight: 600, color: '#fff' }}>
              Candidate
            </Typography>
            <Typography variant="caption" sx={{ color: 'rgba(255,255,255,0.4)', display: 'block' }}>
              Local Desktop Session
            </Typography>
          </Box>
          <Divider sx={{ borderColor: 'rgba(255, 255, 255, 0.06)' }} />
          <MenuItem onClick={() => { setProfileAnchorEl(null); navigate('/profile'); }}>
            Profile
          </MenuItem>
          <MenuItem onClick={() => { setProfileAnchorEl(null); navigate('/settings'); }}>
            Settings
          </MenuItem>
          <Divider sx={{ borderColor: 'rgba(255, 255, 255, 0.06)' }} />
          <MenuItem onClick={handleLogout} sx={{ color: '#FF4444 !important' }}>
            Logout
          </MenuItem>
        </Menu>
      </Toolbar>
    </AppBar>
  );
}
