import React, { useRef, useEffect } from 'react';
import { Box, Typography } from '@mui/material';
import ArrowForwardIosIcon from '@mui/icons-material/ArrowForwardIos';
import EditIcon from '@mui/icons-material/Edit';
import CheckIcon from '@mui/icons-material/Check';

const ACCENT = '#FF4D00';
const ACCENT_GLOW = 'rgba(255, 77, 0, 0.15)';
const SURFACE = '#0F0F0F';
const BORDER = 'rgba(255, 255, 255, 0.08)';
const TEXT = '#FFFFFF';
const TEXT_SEC = '#888888';

interface BlockCardProps {
  title: string;
  icon: React.ReactNode;
  expanded: boolean;
  onToggle: () => void;
  children: React.ReactNode;
  action?: React.ReactNode;
  badge?: React.ReactNode;
  onEdit?: () => void;
  isEditing?: boolean;
  onCloseEdit?: () => void;
}

export default function BlockCard({
  title,
  icon,
  expanded,
  onToggle,
  children,
  action,
  badge,
  onEdit,
  isEditing,
  onCloseEdit,
}: BlockCardProps) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (ref.current && !ref.current.contains(event.target as Node)) {
        if (isEditing && onCloseEdit) {
          onCloseEdit();
        }
      }
    }
    if (isEditing) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, [isEditing, onCloseEdit]);

  const handleEditClick = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (onEdit) onEdit();
  };

  return (
    <Box
      ref={ref}
      sx={{
        backgroundColor: SURFACE,
        border: `1px solid ${isEditing ? ACCENT : BORDER}`,
        borderRadius: 2,
        overflow: 'hidden',
        mb: 2.5,
        transition: 'all 0.2s ease',
        boxShadow: isEditing ? `0 0 20px ${ACCENT_GLOW}` : 'none',
        '&:hover': {
          borderColor: isEditing ? ACCENT : 'rgba(255,255,255,0.12)',
          boxShadow: isEditing ? `0 0 20px ${ACCENT_GLOW}` : '0 4px 20px rgba(0,0,0,0.2)',
        },
      }}
    >
      <Box
        onClick={onToggle}
        sx={{
          display: 'flex',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: 1.25,
          p: 2,
          cursor: 'pointer',
          borderBottom: expanded ? `1px solid ${BORDER}` : 'none',
          transition: 'all 0.2s ease',
          '&:hover': {
            backgroundColor: 'rgba(255,255,255,0.03)',
            '& .block-title': { color: ACCENT },
          },
        }}
      >
        <Box
          sx={{
            color: ACCENT,
            display: 'flex',
            alignItems: 'center',
            transition: 'transform 0.2s ease',
          }}
        >
          {icon}
        </Box>
        <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 1, flex: 1, minWidth: 180 }}>
          <Typography
            className="block-title"
            sx={{
              fontFamily: "'Chakra Petch', sans-serif",
              fontSize: '1rem',
              fontWeight: 600,
              color: isEditing ? ACCENT : TEXT,
              transition: 'color 0.2s ease',
            }}
          >
            {title}
          </Typography>
          {badge}
        </Box>

        {action && (
          <Box
            onClick={(e) => e.stopPropagation()}
            sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 1 }}
          >
            {action}
          </Box>
        )}

        {onEdit && (
          <Box
            onClick={handleEditClick}
            sx={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              p: 0.5,
              borderRadius: 1,
              color: isEditing ? '#22C55E' : TEXT_SEC,
              backgroundColor: isEditing ? 'rgba(34,197,94,0.15)' : 'transparent',
              cursor: 'pointer',
              transition: 'all 0.2s ease',
              '&:hover': {
                backgroundColor: isEditing ? 'rgba(34,197,94,0.25)' : ACCENT_GLOW,
                color: isEditing ? '#22C55E' : ACCENT,
              },
            }}
          >
            {isEditing ? <CheckIcon sx={{ fontSize: 16 }} /> : <EditIcon sx={{ fontSize: 16 }} />}
          </Box>
        )}

        <Box
          sx={{
            width: 20,
            height: 20,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            transform: expanded ? 'rotate(90deg)' : 'rotate(0deg)',
            transition: 'transform 0.25s cubic-bezier(0.4, 0, 0.2, 1)',
            color: TEXT_SEC,
          }}
        >
          <ArrowForwardIosIcon sx={{ fontSize: 12 }} />
        </Box>
      </Box>

      {expanded && (
        <Box sx={{ p: 2.5, backgroundColor: '#0A0A0A' }}>
          {children}
        </Box>
      )}
    </Box>
  );
}
