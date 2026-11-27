import { alpha, Box, Chip, Paper, Typography } from '@mui/material';
import PlaceIcon from '@mui/icons-material/Place';
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline';
import WarningAmberIcon from '@mui/icons-material/WarningAmber';
import dayjs from 'dayjs';
import { HuntActivityItem, HuntSession } from '@/services/collectionService';

interface SessionHeroProps {
  session: HuntSession;
  dayActivities?: HuntActivityItem[];
  slotLabel?: string;
  compact?: boolean;
}

function getStatusColor(status: string): string {
  if (status === 'ACTIVE') return '#FF4D00';
  if (status === 'HALTED') return '#EF4444';
  return '#22C55E';
}

export function SessionHero({
  session,
  dayActivities = [],
  slotLabel,
  compact = false,
}: SessionHeroProps) {
  const statusColor = getStatusColor(session.status);
  const yieldPct = session.jobs_scanned
    ? Math.round((session.matches_found / session.jobs_scanned) * 100)
    : 0;
  const enrichedPct = session.jobs_scanned
    ? Math.round((session.jobs_enriched / session.jobs_scanned) * 100)
    : 0;

  const formattedDate = dayjs(session.id).isValid()
    ? dayjs(session.id).format('DD MMM YYYY')
    : session.id;

  const latestError = dayActivities.find((a) => a.level.toUpperCase() === 'ERROR');
  const latestHaltWarning =
    latestError ||
    dayActivities.find((a) => {
      const lvl = a.level.toUpperCase();
      return (lvl === 'WARNING' || lvl === 'WARN') && a.source.toUpperCase() === 'ORCHESTRATOR';
    });
  const bannerIsError = latestHaltWarning?.level.toUpperCase() === 'ERROR';

  const metrics = [
    { label: 'Scanned', value: String(session.jobs_scanned), color: '#3B82F6' },
    {
      label: 'Enriched',
      value: compact ? String(session.jobs_enriched) : `${session.jobs_enriched} (${enrichedPct}%)`,
      color: '#F59E0B',
    },
    { label: 'Screened', value: String(session.jobs_classified), color: '#A855F7' },
    {
      label: 'Matches',
      value: `${session.matches_found} (${yieldPct}%)`,
      color: '#22C55E',
    },
  ];

  return (
    <Paper
      sx={{
        px: 2,
        py: 1.4,
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'center',
        backgroundColor: '#0B0B0B',
        border: `1px solid ${session.status === 'HALTED' ? alpha('#EF4444', 0.35) : 'rgba(255,255,255,0.07)'}`,
        borderRadius: 1.5,
      }}
    >
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: 1.25,
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.85, flexWrap: 'wrap' }}>
          {slotLabel && (
            <Chip
              label={slotLabel}
              size="small"
              sx={{
                height: 18,
                fontSize: '0.56rem',
                fontFamily: "'JetBrains Mono', monospace",
                fontWeight: 900,
                bgcolor: alpha('#FF4D00', 0.16),
                color: '#FF4D00',
                borderRadius: 0.75,
              }}
            />
          )}
          <Typography
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontWeight: 800,
              fontSize: '0.8rem',
              color: '#FFFFFF',
              whiteSpace: 'nowrap',
            }}
          >
            {formattedDate}
          </Typography>
          <Chip
            label={session.status}
            size="small"
            sx={{
              height: 19,
              fontSize: '0.58rem',
              fontFamily: "'JetBrains Mono', monospace",
              fontWeight: 800,
              bgcolor: alpha(statusColor, 0.14),
              color: statusColor,
              border: `1px solid ${alpha(statusColor, 0.35)}`,
              borderRadius: 0.75,
            }}
          />
          {!compact && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.4, color: 'text.secondary', ml: 0.25 }}>
              <PlaceIcon sx={{ fontSize: 13, color: 'primary.main' }} />
              <Typography
                variant="caption"
                sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.66rem' }}
              >
                {session.location || 'Global Search'}
              </Typography>
            </Box>
          )}
        </Box>

        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: compact ? 1.5 : { xs: 2, md: 3 },
          }}
        >
          {metrics.map((m) => (
            <Box
              key={m.label}
              sx={{ display: 'flex', alignItems: 'baseline', gap: 0.55, whiteSpace: 'nowrap' }}
            >
              <Typography
                variant="caption"
                sx={{
                  color: 'text.secondary',
                  fontSize: '0.62rem',
                  fontFamily: "'JetBrains Mono', monospace",
                }}
              >
                {m.label}
              </Typography>
              <Typography
                sx={{
                  fontWeight: 800,
                  fontSize: compact ? '0.78rem' : '0.84rem',
                  fontFamily: "'JetBrains Mono', monospace",
                  color: m.color,
                }}
              >
                {m.value}
              </Typography>
            </Box>
          ))}
        </Box>
      </Box>

      {session.status === 'HALTED' && latestHaltWarning && (
        <Box
          sx={{
            mt: 1.1,
            pt: 0.9,
            borderTop: `1px solid ${bannerIsError ? 'rgba(239, 68, 68, 0.2)' : 'rgba(245, 158, 11, 0.2)'}`,
            display: 'flex',
            alignItems: 'center',
            gap: 0.75,
          }}
        >
          {bannerIsError ? (
            <ErrorOutlineIcon sx={{ fontSize: 14, color: '#EF4444', flexShrink: 0 }} />
          ) : (
            <WarningAmberIcon sx={{ fontSize: 14, color: '#F59E0B', flexShrink: 0 }} />
          )}
          <Typography
            variant="caption"
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.66rem',
              color: bannerIsError ? '#FCA5A5' : '#FDE68A',
            }}
          >
            [{latestHaltWarning.source}] {latestHaltWarning.message}
          </Typography>
        </Box>
      )}
    </Paper>
  );
}
