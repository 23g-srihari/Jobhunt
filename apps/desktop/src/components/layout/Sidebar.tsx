import { useLocation, useNavigate } from 'react-router-dom';
import { Box, Typography } from '@mui/material';
import DashboardIcon from '@mui/icons-material/Dashboard';
import WorkIcon from '@mui/icons-material/Work';
import PersonIcon from '@mui/icons-material/Person';
import TerminalIcon from '@mui/icons-material/Terminal';
import SettingsIcon from '@mui/icons-material/Settings';
import LogoutIcon from '@mui/icons-material/Logout';
import { useUserProfile } from '@/context/UserProfileContext';
import { useAuth } from '@/context/AuthContext';

const ACCENT = '#FF4D00';
const SURFACE = '#111111';
const BORDER = 'rgba(255, 255, 255, 0.06)';
const TEXT_PRIMARY = '#FFFFFF';
const TEXT_SECONDARY = '#888888';
const TEXT_MUTED = '#444444';

export const NAV_WIDTH = 240;

export interface SidebarProps {
  onClose?: () => void;
  mobile?: boolean;
}

const navItems = [
  { num: '01', label: 'Dashboard', icon: <DashboardIcon sx={{ fontSize: 20 }} />, path: '/dashboard' },
  { num: '02', label: 'Jobs', icon: <WorkIcon sx={{ fontSize: 20 }} />, path: '/jobs' },
  { num: '03', label: 'Profile', icon: <PersonIcon sx={{ fontSize: 20 }} />, path: '/profile' },
  { num: '04', label: 'Hunt Logs', icon: <TerminalIcon sx={{ fontSize: 20 }} />, path: '/hunt-logs' },
  { num: '05', label: 'Settings', icon: <SettingsIcon sx={{ fontSize: 20 }} />, path: '/settings' },
] as const;

export default function Sidebar({ onClose, mobile }: SidebarProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const pathname = location.pathname;
  const { fullName, initials, avatarUrl } = useUserProfile();
  const { lock } = useAuth();

  const displayName = fullName.trim() || 'OPERATOR';

  const handleNavigation = (path: string) => {
    navigate(path);
    onClose?.();
  };

  const handleLogout = () => {
    if (typeof window !== 'undefined') {
      localStorage.removeItem('jobhunt_session_token');
    }
    lock();
  };

  return (
    <Box
      sx={{
        position: mobile ? 'relative' : 'fixed',
        left: 0,
        top: 0,
        bottom: 0,
        width: NAV_WIDTH,
        backgroundColor: SURFACE,
        borderRight: mobile ? 'none' : `1px solid ${BORDER}`,
        display: 'flex',
        flexDirection: 'column',
        zIndex: 1300,
      }}
    >
      {/* Header */}
      <Box
        sx={{
          p: 3,
          borderBottom: `1px solid ${BORDER}`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <Typography
          sx={{
            fontFamily: "'Chakra Petch', sans-serif",
            fontSize: '1rem',
            fontWeight: 700,
            letterSpacing: '0.15em',
            color: ACCENT,
          }}
        >
          JOBHUNT
        </Typography>
        <Box
          sx={{
            width: 6,
            height: 6,
            backgroundColor: ACCENT,
            animation: 'pulse 2s ease-in-out infinite',
            '@keyframes pulse': {
              '0%, 100%': { opacity: 1 },
              '50%': { opacity: 0.4 },
            },
          }}
        />
      </Box>

      {/* Navigation List */}
      <Box sx={{ py: 2, flex: 1, overflowY: 'auto' }}>
        {navItems.map((item) => {
          const isActive = pathname === item.path || (item.path === '/dashboard' && pathname === '/');
          return (
            <Box
              key={item.path}
              onClick={() => handleNavigation(item.path)}
              sx={{
                px: 3,
                py: 1.5,
                display: 'flex',
                alignItems: 'center',
                gap: 2,
                cursor: 'pointer',
                position: 'relative',
                transition: 'all 0.15s ease',
                backgroundColor: isActive ? 'rgba(255, 77, 0, 0.05)' : 'transparent',
                '&:hover': {
                  backgroundColor: 'rgba(255, 255, 255, 0.03)',
                  '& .nav-num': { color: ACCENT },
                  '& .nav-label': { color: TEXT_PRIMARY },
                },
              }}
            >
              {/* Active Indicator Bar */}
              {isActive && (
                <Box
                  sx={{
                    position: 'absolute',
                    left: 0,
                    top: 0,
                    bottom: 0,
                    width: 3,
                    backgroundColor: ACCENT,
                  }}
                />
              )}

              {/* Number Index */}
              <Typography
                className="nav-num"
                sx={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.7rem',
                  fontWeight: 600,
                  color: isActive ? ACCENT : TEXT_MUTED,
                  width: 18,
                  transition: 'color 0.15s ease',
                }}
              >
                {item.num}
              </Typography>

              {/* Icon */}
              <Box
                sx={{
                  color: isActive ? ACCENT : TEXT_SECONDARY,
                  display: 'flex',
                  alignItems: 'center',
                  transition: 'color 0.15s ease',
                }}
              >
                {item.icon}
              </Box>

              {/* Label */}
              <Typography
                className="nav-label"
                sx={{
                  fontFamily: "'Chakra Petch', sans-serif",
                  fontSize: '0.85rem',
                  fontWeight: isActive ? 600 : 500,
                  letterSpacing: '0.05em',
                  color: isActive ? TEXT_PRIMARY : TEXT_SECONDARY,
                  transition: 'color 0.15s ease',
                }}
              >
                {item.label}
              </Typography>
            </Box>
          );
        })}
      </Box>

      {/* Footer / User & Logout */}
      <Box
        sx={{
          p: 2,
          borderTop: `1px solid ${BORDER}`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <Box
          onClick={() => handleNavigation('/profile')}
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 1.5,
            cursor: 'pointer',
            flex: 1,
            minWidth: 0,
            p: 0.5,
            borderRadius: 1,
            transition: 'background-color 0.15s ease',
            '&:hover': {
              backgroundColor: 'rgba(255, 255, 255, 0.04)',
            },
          }}
          title="View Profile"
        >
          <Box
            sx={{
              width: 30,
              height: 30,
              borderRadius: 0.75,
              backgroundColor: 'rgba(255, 77, 0, 0.1)',
              border: `1px solid rgba(255, 77, 0, 0.3)`,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0,
              overflow: 'hidden',
            }}
          >
            {avatarUrl ? (
              <Box
                component="img"
                src={avatarUrl}
                alt={displayName}
                sx={{ width: '100%', height: '100%', objectFit: 'cover' }}
              />
            ) : (
              <Typography
                sx={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.75rem',
                  fontWeight: 700,
                  color: ACCENT,
                }}
              >
                {initials}
              </Typography>
            )}
          </Box>
          <Box sx={{ minWidth: 0, flex: 1 }}>
            <Typography
              sx={{
                fontFamily: "'Chakra Petch', sans-serif",
                fontSize: '0.8rem',
                fontWeight: 600,
                color: TEXT_PRIMARY,
                lineHeight: 1.2,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
                maxWidth: 130,
              }}
            >
              {displayName.toUpperCase()}
            </Typography>
            <Typography
              sx={{
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.65rem',
                color: '#22C55E',
              }}
            >
              ONLINE
            </Typography>
          </Box>
        </Box>

        <Box
          onClick={handleLogout}
          sx={{
            p: 1,
            cursor: 'pointer',
            color: TEXT_MUTED,
            display: 'flex',
            alignItems: 'center',
            borderRadius: 0.5,
            transition: 'all 0.15s ease',
            '&:hover': {
              color: '#EF4444',
              backgroundColor: 'rgba(239, 68, 68, 0.1)',
            },
          }}
          title="Sign Out / Lock App"
        >
          <LogoutIcon sx={{ fontSize: 18 }} />
        </Box>
      </Box>
    </Box>
  );
}
