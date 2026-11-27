import { useRef, useState } from 'react';
import {
  Box,
  Chip,
  IconButton,
  Popover,
  Tooltip,
  Typography,
} from '@mui/material';
import NotificationsIcon from '@mui/icons-material/Notifications';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome';
import CloudDoneIcon from '@mui/icons-material/CloudDone';
import WarningAmberIcon from '@mui/icons-material/WarningAmber';
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline';
import DoneAllIcon from '@mui/icons-material/DoneAll';
import DeleteIcon from '@mui/icons-material/Delete';
import { AppNotification } from '@/context/NotificationContext';
import { formatRelativeTime } from '@/utils/format';

export interface NotificationCenterPopoverProps {
  anchorEl: HTMLElement | null;
  onClose: () => void;
  notifications: AppNotification[];
  unreadCount: number;
  onMarkAsRead: (id: string) => void;
  onMarkAllRead: () => void;
  onDelete: (id: string) => void;
  onClearAll: () => void;
  onItemAction?: (item: AppNotification) => void;
}

interface SwipeableNotificationItemProps {
  item: AppNotification;
  onSelect: (item: AppNotification) => void;
  onDelete: (id: string) => void;
}

function formatNotifTimestamp(raw: string): string {
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return raw;
  return formatRelativeTime(raw);
}

function getTypeStyle(type: AppNotification['type']) {
  if (type === 'crawl') {
    return {
      bg: 'rgba(34, 197, 94, 0.12)',
      color: '#22C55E',
      icon: <CheckCircleIcon sx={{ fontSize: 16 }} />,
    };
  }
  if (type === 'match') {
    return {
      bg: 'rgba(96, 165, 250, 0.12)',
      color: '#60A5FA',
      icon: <AutoAwesomeIcon sx={{ fontSize: 16 }} />,
    };
  }
  if (type === 'sync') {
    return {
      bg: 'rgba(255, 77, 0, 0.12)',
      color: '#FF4D00',
      icon: <CloudDoneIcon sx={{ fontSize: 16 }} />,
    };
  }
  if (type === 'warning') {
    return {
      bg: 'rgba(245, 158, 11, 0.12)',
      color: '#F59E0B',
      icon: <WarningAmberIcon sx={{ fontSize: 16 }} />,
    };
  }
  if (type === 'error') {
    return {
      bg: 'rgba(239, 68, 68, 0.12)',
      color: '#EF4444',
      icon: <ErrorOutlineIcon sx={{ fontSize: 16 }} />,
    };
  }
  return {
    bg: 'rgba(255, 255, 255, 0.05)',
    color: 'rgba(255, 255, 255, 0.6)',
    icon: <NotificationsIcon sx={{ fontSize: 16 }} />,
  };
}

function SwipeableNotificationItem({
  item,
  onSelect,
  onDelete,
}: SwipeableNotificationItemProps) {
  const [offsetX, setOffsetX] = useState(0);
  const [isDragging, setIsDragging] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const startXRef = useRef(0);
  const isDraggingRef = useRef(false);

  const handleTouchStart = (e: React.TouchEvent) => {
    startXRef.current = e.touches[0].clientX;
    isDraggingRef.current = true;
    setIsDragging(true);
  };

  const handleTouchMove = (e: React.TouchEvent) => {
    if (!isDraggingRef.current) return;
    const diff = e.touches[0].clientX - startXRef.current;
    if (diff < 0) {
      setOffsetX(Math.max(diff, -150));
    } else {
      setOffsetX(0);
    }
  };

  const handleTouchEnd = () => {
    if (!isDraggingRef.current) return;
    isDraggingRef.current = false;
    setIsDragging(false);

    if (offsetX < -75) {
      setIsDeleting(true);
      setOffsetX(-400);
      setTimeout(() => {
        onDelete(item.id);
      }, 240);
    } else {
      setOffsetX(0);
    }
  };

  const handleDirectDelete = (e: React.MouseEvent) => {
    e.stopPropagation();
    setIsDeleting(true);
    setOffsetX(-400);
    setTimeout(() => {
      onDelete(item.id);
    }, 240);
  };

  const badge = getTypeStyle(item.type);

  return (
    <Box
      sx={{
        position: 'relative',
        overflow: 'hidden',
        borderBottom: '1px solid rgba(255, 255, 255, 0.05)',
        maxHeight: isDeleting ? 0 : 140,
        opacity: isDeleting ? 0 : 1,
        transition: isDeleting ? 'max-height 0.25s ease, opacity 0.2s ease' : 'none',
        backgroundColor: '#0D0D0F',
      }}
    >
      {/* Red Background Delete Action Revealed on Swipe Left */}
      {offsetX < 0 && (
        <Box
          onClick={handleDirectDelete}
          sx={{
            position: 'absolute',
            top: 0,
            bottom: 0,
            right: 0,
            width: '100%',
            backgroundColor: '#DC2626',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'flex-end',
            pr: 2.5,
            cursor: 'pointer',
            color: '#FFFFFF',
            gap: 1,
          }}
        >
          <Typography
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.65rem',
              fontWeight: 800,
              letterSpacing: '0.05em',
            }}
          >
            DELETE
          </Typography>
          <DeleteIcon sx={{ fontSize: 18 }} />
        </Box>
      )}

      {/* Main Foreground Item */}
      <Box
        onClick={() => {
          if (Math.abs(offsetX) < 5) {
            onSelect(item);
          }
        }}
        onTouchStart={handleTouchStart}
        onTouchMove={handleTouchMove}
        onTouchEnd={handleTouchEnd}
        sx={{
          p: 2,
          userSelect: 'none',
          cursor: 'pointer',
          backgroundColor: item.read ? '#0D0D0F' : '#141418',
          transform: `translateX(${offsetX}px)`,
          transition: isDragging
            ? 'none'
            : 'transform 0.2s cubic-bezier(0.2, 0, 0, 1), background-color 0.2s',
          display: 'flex',
          gap: 1.5,
          alignItems: 'flex-start',
          position: 'relative',
          zIndex: 1,
          '&:hover': {
            backgroundColor: item.read ? '#16161A' : '#1D1D22',
            '& .delete-btn': { opacity: 1 },
          },
        }}
      >
        <Box
          sx={{
            width: 32,
            height: 32,
            borderRadius: 1,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexShrink: 0,
            mt: 0.25,
            backgroundColor: badge.bg,
            color: badge.color,
          }}
        >
          {badge.icon}
        </Box>

        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 0.25 }}>
            <Typography
              sx={{
                fontFamily: "'JetBrains Mono', monospace",
                fontWeight: item.read ? 600 : 800,
                fontSize: '0.8rem',
                color: item.read ? 'rgba(255,255,255,0.8)' : '#fff',
              }}
            >
              {item.title}
            </Typography>
            <Typography
              sx={{
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.62rem',
                color: 'rgba(255,255,255,0.35)',
                flexShrink: 0,
                ml: 1,
              }}
            >
              {formatNotifTimestamp(item.timestamp)}
            </Typography>
          </Box>
          <Typography sx={{ fontSize: '0.75rem', color: 'rgba(255,255,255,0.55)', lineHeight: 1.4 }}>
            {item.message}
          </Typography>
        </Box>

        {!item.read && (
          <Box
            sx={{
              width: 6,
              height: 6,
              borderRadius: '50%',
              backgroundColor: '#FF4D00',
              flexShrink: 0,
              mt: 1,
            }}
          />
        )}

        <Tooltip title="Delete notification">
          <IconButton
            className="delete-btn"
            size="small"
            onClick={handleDirectDelete}
            sx={{
              opacity: { xs: 1, sm: 0 },
              transition: 'opacity 0.15s, color 0.15s',
              color: 'rgba(255,255,255,0.3)',
              p: 0.5,
              '&:hover': { color: '#EF4444' },
            }}
          >
            <DeleteIcon sx={{ fontSize: 16 }} />
          </IconButton>
        </Tooltip>
      </Box>
    </Box>
  );
}

export function NotificationCenterPopover({
  anchorEl,
  onClose,
  notifications,
  unreadCount,
  onMarkAsRead,
  onMarkAllRead,
  onDelete,
  onClearAll,
  onItemAction,
}: NotificationCenterPopoverProps) {
  return (
    <Popover
      open={Boolean(anchorEl)}
      anchorEl={anchorEl}
      onClose={onClose}
      anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      transformOrigin={{ vertical: 'top', horizontal: 'right' }}
      PaperProps={{
        sx: {
          mt: 1.5,
          width: { xs: 320, sm: 380 },
          maxHeight: 520,
          backgroundColor: '#0D0D0F',
          border: '1px solid rgba(255, 255, 255, 0.1)',
          borderRadius: 2,
          boxShadow: '0 24px 48px rgba(0, 0, 0, 0.85)',
          overflow: 'hidden',
          display: 'flex',
          flexDirection: 'column',
        },
      }}
    >
      {/* Header */}
      <Box
        sx={{
          p: 2,
          pb: 1.5,
          borderBottom: '1px solid rgba(255, 255, 255, 0.07)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          backgroundColor: 'rgba(255, 255, 255, 0.02)',
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <Typography
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.82rem',
              fontWeight: 800,
              color: '#fff',
              letterSpacing: '0.05em',
            }}
          >
            NOTIFICATIONS
          </Typography>
          {unreadCount > 0 && (
            <Chip
              label={`${unreadCount} NEW`}
              size="small"
              sx={{
                height: 18,
                fontSize: '0.58rem',
                fontFamily: "'JetBrains Mono', monospace",
                fontWeight: 800,
                backgroundColor: 'rgba(255, 77, 0, 0.15)',
                color: '#FF4D00',
                border: '1px solid rgba(255, 77, 0, 0.3)',
              }}
            />
          )}
        </Box>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
          {unreadCount > 0 && (
            <Tooltip title="Mark all as read">
              <IconButton
                size="small"
                onClick={onMarkAllRead}
                sx={{ color: 'rgba(255,255,255,0.4)', '&:hover': { color: '#FF4D00' } }}
              >
                <DoneAllIcon sx={{ fontSize: 16 }} />
              </IconButton>
            </Tooltip>
          )}
          {notifications.length > 0 && (
            <Tooltip title="Clear all">
              <IconButton
                size="small"
                onClick={onClearAll}
                sx={{ color: 'rgba(255,255,255,0.4)', '&:hover': { color: '#FF4444' } }}
              >
                <DeleteIcon sx={{ fontSize: 16 }} />
              </IconButton>
            </Tooltip>
          )}
        </Box>
      </Box>

      {/* Notifications List */}
      <Box sx={{ overflowY: 'auto', maxHeight: 420 }}>
        {notifications.length === 0 ? (
          <Box sx={{ p: 4, textAlign: 'center' }}>
            <Typography
              sx={{
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.75rem',
                color: 'rgba(255,255,255,0.4)',
                mb: 0.5,
              }}
            >
              NO NOTIFICATIONS
            </Typography>
            <Typography sx={{ fontSize: '0.72rem', color: 'rgba(255,255,255,0.28)' }}>
              All job crawls and pipeline events are cleared.
            </Typography>
          </Box>
        ) : (
          notifications.map((item) => (
            <SwipeableNotificationItem
              key={item.id}
              item={item}
              onSelect={(selected) => {
                onMarkAsRead(selected.id);
                onItemAction?.(selected);
              }}
              onDelete={onDelete}
            />
          ))
        )}
      </Box>
    </Popover>
  );
}
