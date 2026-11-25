import React from 'react';
import { Box, Typography } from '@mui/material';

export const ACCENT = '#FF4D00';
export const ACCENT_GLOW = 'rgba(255, 77, 0, 0.15)';
export const SURFACE = '#0F0F0F';
export const SURFACE_ELEVATED = '#141414';
export const BORDER = 'rgba(255, 255, 255, 0.08)';
export const TEXT = '#FFFFFF';
export const TEXT_SEC = '#888888';
export const TEXT_MUTE = '#444444';

export function StatusBadge({ active, label }: { active: boolean; label: string }) {
  return (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'center',
        gap: 1,
        px: 1.5,
        py: 0.6,
        backgroundColor: active ? 'rgba(34, 197, 94, 0.12)' : 'rgba(0,0,0,0.3)',
        border: `1px solid ${active ? '#22C55E' : BORDER}`,
        borderRadius: 0.75,
        boxShadow: active
          ? '0 0 16px rgba(34, 197, 94, 0.45), inset 0 0 8px rgba(34, 197, 94, 0.2)'
          : 'none',
        transition: 'all 0.3s ease',
      }}
    >
      <Box
        sx={{
          width: 7,
          height: 7,
          borderRadius: '50%',
          backgroundColor: active ? '#22C55E' : TEXT_MUTE,
          boxShadow: active ? '0 0 8px #22C55E, 0 0 14px #22C55E' : 'none',
        }}
      />
      <Typography
        sx={{
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: '0.65rem',
          fontWeight: active ? 800 : 500,
          color: active ? '#22C55E' : TEXT_SEC,
          textTransform: 'uppercase',
          letterSpacing: '0.1em',
        }}
      >
        {label}
      </Typography>
    </Box>
  );
}

export function SectionHeader({
  icon: Icon,
  title,
  subtitle,
  status,
  statusLabel,
}: {
  icon?: React.ComponentType<{ sx?: Record<string, unknown> }>;
  title: string;
  subtitle: string;
  status?: boolean;
  statusLabel?: string;
}) {
  return (
    <Box sx={{ mb: 4 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, mb: 1 }}>
        {Icon && (
          <Box
            sx={{
              width: 40,
              height: 40,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              backgroundColor: ACCENT_GLOW,
              border: `1px solid ${ACCENT}`,
              borderRadius: 1,
            }}
          >
            <Icon sx={{ fontSize: 20, color: ACCENT }} />
          </Box>
        )}
        <Box sx={{ flex: 1 }}>
          <Typography
            sx={{
              fontFamily: "'Chakra Petch', sans-serif",
              fontSize: '1.5rem',
              fontWeight: 700,
              color: TEXT,
            }}
          >
            {title}
          </Typography>
          <Typography
            sx={{
              fontFamily: "'Chakra Petch', sans-serif",
              fontSize: '0.85rem',
              color: TEXT_SEC,
            }}
          >
            {subtitle}
          </Typography>
        </Box>
        {status !== undefined && statusLabel && (
          <StatusBadge active={status} label={statusLabel} />
        )}
      </Box>
      <Box sx={{ height: 1, backgroundColor: BORDER, mt: 2 }} />
    </Box>
  );
}

export function SettingCard({
  children,
  sx,
}: {
  children: React.ReactNode;
  sx?: Record<string, unknown>;
}) {
  return (
    <Box
      sx={{
        backgroundColor: SURFACE,
        border: `1px solid ${BORDER}`,
        borderRadius: 1.5,
        p: 3,
        ...sx,
      }}
    >
      {children}
    </Box>
  );
}
