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
  Badge,
} from '@mui/material';
import MenuIcon from '@mui/icons-material/Menu';
import RefreshIcon from '@mui/icons-material/Refresh';
import NotificationsIcon from '@mui/icons-material/Notifications';
import FiberManualRecordIcon from '@mui/icons-material/FiberManualRecord';
import LockOutlinedIcon from '@mui/icons-material/LockOutlined';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '@/context/AuthContext';
import { useUserProfile } from '@/context/UserProfileContext';
import { useNotifications } from '@/context/NotificationContext';
import { NotificationCenterPopover } from './NotificationCenterPopover';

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
  const { lock } = useAuth();
  const { fullName, initials, avatarUrl } = useUserProfile();
  const {
    notifications,
    unreadCount,
    codeRed,
    markAsRead,
    markAllRead,
    deleteNotification,
    clearAllNotifications,
  } = useNotifications();

  const [profileAnchorEl, setProfileAnchorEl] = useState<null | HTMLElement>(null);
  const [notifAnchorEl, setNotifAnchorEl] = useState<null | HTMLElement>(null);

  const displayName = fullName.trim() || 'Candidate';

  const handleProfileClick = (event: React.MouseEvent<HTMLElement>) => {
    setProfileAnchorEl(event.currentTarget);
  };

  const handleLock = () => {
    setProfileAnchorEl(null);
    lock();
  };

  return (
    <AppBar
      position="fixed"
      sx={{
        height: TOPBAR_HEIGHT,
        backgroundColor: codeRed.active ? 'rgba(42, 6, 6, 0.94)' : 'rgba(5, 5, 5, 0.85)',
        backdropFilter: 'blur(16px)',
        borderBottom: codeRed.active
          ? '1px solid rgba(239, 68, 68, 0.65)'
          : '1px solid rgba(255, 255, 255, 0.06)',
        boxShadow: codeRed.active ? '0 0 24px rgba(239, 68, 68, 0.35)' : 'none',
        transition: 'background-color 0.25s, border-color 0.25s',
        zIndex: (theme) => theme.zIndex.drawer + 1,
      }}
    >
      <Toolbar sx={{ height: TOPBAR_HEIGHT, minHeight: `${TOPBAR_HEIGHT}px !important`, px: { xs: 2, sm: 3 } }}>
        {showMenuButton && (
          <IconButton
            edge="start"
            color="inherit"
            aria-label="menu"
            onClick={onMenuClick}
            sx={{ mr: 2, display: { md: 'none' } }}
          >
            <MenuIcon />
          </IconButton>
        )}

        {/* Brand / Logo */}
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexGrow: 1 }}>
          <Typography
            variant="h6"
            component="div"
            sx={{
              fontFamily: "'Chakra Petch', sans-serif",
              fontWeight: 800,
              fontSize: '1.25rem',
              letterSpacing: '0.05em',
              background: codeRed.active
                ? 'linear-gradient(135deg, #EF4444 0%, #FCA5A5 100%)'
                : 'linear-gradient(135deg, #FF4D00 0%, #FF7A00 100%)',
              WebkitBackgroundClip: 'text',
              WebkitTextFillColor: 'transparent',
              display: 'flex',
              alignItems: 'center',
              gap: 0.8,
            }}
          >
            JOBHUNT
          </Typography>

          <Box
            sx={{
              display: { xs: 'none', sm: 'flex' },
              alignItems: 'center',
              gap: 0.6,
              px: 1,
              py: 0.25,
              borderRadius: 1,
              backgroundColor: codeRed.active
                ? 'rgba(239, 68, 68, 0.2)'
                : 'rgba(34, 197, 94, 0.08)',
              border: codeRed.active
                ? '1px solid rgba(239, 68, 68, 0.65)'
                : '1px solid rgba(34, 197, 94, 0.2)',
              animation: codeRed.active ? 'codeRedBadgeBlink 0.9s infinite ease-in-out' : 'none',
              '@keyframes codeRedBadgeBlink': {
                '0%, 100%': { opacity: 1 },
                '50%': { opacity: 0.35 },
              },
            }}
          >
            <FiberManualRecordIcon
              sx={{ fontSize: 8, color: codeRed.active ? '#EF4444' : '#22C55E' }}
            />
            <Typography
              variant="caption"
              sx={{
                color: codeRed.active ? '#FCA5A5' : '#22C55E',
                fontWeight: 700,
                fontSize: '0.65rem',
                letterSpacing: '0.08em',
                fontFamily: "'JetBrains Mono', monospace",
              }}
            >
              {codeRed.active ? 'CODE RED' : 'ACTIVE'}
            </Typography>
          </Box>
        </Box>

        {/* Right Action Icons */}
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          {onRefresh && (
            <IconButton
              onClick={onRefresh}
              disabled={isLoading}
              size="small"
              sx={{
                color: 'rgba(255, 255, 255, 0.7)',
                '&:hover': { color: '#FF4D00', backgroundColor: 'rgba(255, 77, 0, 0.08)' },
              }}
            >
              {isLoading ? (
                <CircularProgress size={18} sx={{ color: '#FF4D00' }} />
              ) : (
                <RefreshIcon sx={{ fontSize: 20 }} />
              )}
            </IconButton>
          )}

          {/* Notifications Center Bell */}
          <IconButton
            size="small"
            aria-label="notifications"
            onClick={(e) => setNotifAnchorEl(e.currentTarget)}
            sx={{
              color: notifAnchorEl ? '#FF4D00' : 'rgba(255, 255, 255, 0.7)',
              backgroundColor: notifAnchorEl ? 'rgba(255, 77, 0, 0.1)' : 'transparent',
              transition: 'all 0.2s',
              '&:hover': {
                color: '#FF4D00',
                backgroundColor: 'rgba(255, 77, 0, 0.08)',
              },
            }}
          >
            <Badge
              badgeContent={unreadCount}
              color="error"
              sx={{
                '& .MuiBadge-badge': {
                  backgroundColor: '#FF4D00',
                  color: '#000',
                  fontWeight: 900,
                  fontSize: '0.6rem',
                  height: 16,
                  minWidth: 16,
                },
              }}
            >
              <NotificationsIcon sx={{ fontSize: 19 }} />
            </Badge>
          </IconButton>

          <Divider orientation="vertical" flexItem sx={{ height: 20, my: 'auto', borderColor: 'rgba(255, 255, 255, 0.08)' }} />

          {/* User Profile Circular Avatar Button */}
          <IconButton
            onClick={handleProfileClick}
            size="small"
            sx={{
              p: 0.5,
              border: '1px solid',
              borderColor: profileAnchorEl ? '#FF4D00' : 'rgba(255, 255, 255, 0.12)',
              transition: 'border-color 0.2s',
              '&:hover': {
                borderColor: '#FF4D00',
              },
            }}
          >
            <Avatar
              src={avatarUrl || undefined}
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
              {initials}
            </Avatar>
          </IconButton>
        </Box>

        {/* Notifications Popover Dropdown */}
        <NotificationCenterPopover
          anchorEl={notifAnchorEl}
          onClose={() => setNotifAnchorEl(null)}
          notifications={notifications}
          unreadCount={unreadCount}
          onMarkAsRead={markAsRead}
          onMarkAllRead={markAllRead}
          onDelete={deleteNotification}
          onClearAll={clearAllNotifications}
          onItemAction={(item) => {
            if (item.actionRoute) {
              setNotifAnchorEl(null);
              navigate(item.actionRoute);
            }
          }}
        />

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
              {displayName}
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
          <MenuItem onClick={handleLock} sx={{ color: '#FF7A00 !important', display: 'flex', alignItems: 'center', gap: 1 }}>
            <LockOutlinedIcon sx={{ fontSize: 16 }} />
            Lock App
          </MenuItem>
        </Menu>
      </Toolbar>
    </AppBar>
  );
}
