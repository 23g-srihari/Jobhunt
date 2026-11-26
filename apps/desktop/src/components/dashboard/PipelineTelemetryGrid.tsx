import { useMemo } from 'react';
import { Box, Typography, alpha, LinearProgress, Stack } from '@mui/material';
import { Job } from '@/types/job';

export interface PipelineTelemetryGridProps {
  jobs: Job[];
  rawJobsFound?: number;
  matchThreshold?: number;
  vertical?: boolean;
}

export function PipelineTelemetryGrid({
  jobs,
  rawJobsFound,
  matchThreshold = 70,
  vertical,
}: PipelineTelemetryGridProps) {
  const stats = useMemo(() => {
    const approvedTotal = jobs.length;
    const foundTotal = Math.max(rawJobsFound ?? approvedTotal, approvedTotal);
    const highQuality = jobs.filter((j) => (j.matchScore || 0) >= matchThreshold).length;
    const unappliedQueue = jobs.filter((j) => j.status === 'TAILORED').length;
    const applied = jobs.filter((j) => j.status !== 'TAILORED').length;
    const interviews = jobs.filter(
      (j) => j.status === 'SCREENING' || j.status === 'TECHNICAL'
    ).length;
    const accepted = jobs.filter((j) => j.status === 'ACCEPTED').length;
    const closedOutcomes = jobs.filter(
      (j) => j.status === 'ACCEPTED' || j.status === 'REJECTED' || j.status === 'GHOSTED'
    ).length;

    const highQualityPct =
      foundTotal > 0 ? Math.min(Math.round((highQuality / foundTotal) * 100), 100) : 0;
    const tailoredPct =
      foundTotal > 0 ? Math.min(Math.round((approvedTotal / foundTotal) * 100), 100) : 0;
    const appliedPct =
      approvedTotal > 0 ? Math.min(Math.round((applied / approvedTotal) * 100), 100) : 0;
    const interviewsPct =
      applied > 0 ? Math.min(Math.round((interviews / applied) * 100), 100) : 0;
    const acceptPct =
      closedOutcomes > 0 ? Math.min(Math.round((accepted / closedOutcomes) * 100), 100) : 0;

    return {
      found: { total: foundTotal, sub: highQuality, percent: highQualityPct, color: '#FFFFFF' },
      tailored: {
        total: approvedTotal,
        sub: unappliedQueue,
        percent: tailoredPct,
        color: '#FF4D00',
      },
      applied: { total: applied, sub: appliedPct, percent: appliedPct, color: '#00A3FF' },
      interviews: {
        total: interviews,
        sub: interviews,
        percent: interviewsPct,
        color: '#A855F7',
      },
      accepted: {
        total: accepted,
        sub: acceptPct,
        percent: acceptPct,
        color: '#22C55E',
      },
    };
  }, [jobs, rawJobsFound, matchThreshold]);

  return (
    <Box sx={{ width: '100%', minWidth: 0 }}>
      <Box
        sx={{
          display: 'grid',
          gridTemplateColumns: vertical
            ? 'minmax(0, 1fr)'
            : { xs: 'minmax(0, 1fr)', sm: 'repeat(2, minmax(0, 1fr))', lg: 'repeat(5, minmax(0, 1fr))' },
          gap: 2,
          alignItems: 'stretch',
        }}
      >
        <TelemetryCard
          color={stats.found.color}
          title="Jobs Found"
          value={stats.found.total}
          subValue={`${stats.found.sub} High Quality (${matchThreshold}%+)`}
          percent={stats.found.percent}
        />
        <TelemetryCard
          color={stats.tailored.color}
          title="Tailored"
          value={stats.tailored.total}
          subValue={`${stats.tailored.sub} In Queue`}
          percent={stats.tailored.percent}
        />
        <TelemetryCard
          color={stats.applied.color}
          title="Applied"
          value={stats.applied.total}
          subValue={`${stats.applied.sub}% Send Rate`}
          percent={stats.applied.percent}
        />
        <TelemetryCard
          color={stats.interviews.color}
          title="Interviews"
          value={stats.interviews.total}
          subValue={`${stats.interviews.sub} Active Rounds`}
          percent={stats.interviews.percent}
        />
        <TelemetryCard
          color={stats.accepted.color}
          title="Accepted"
          value={stats.accepted.total}
          subValue={`${stats.accepted.sub}% Accept Rate`}
          percent={stats.accepted.percent}
        />
      </Box>
    </Box>
  );
}

interface TelemetryCardProps {
  color: string;
  title: string;
  value: number;
  subValue: string;
  percent: number;
}

function TelemetryCard({ color, title, value, subValue, percent }: TelemetryCardProps) {
  return (
    <Box
      sx={{
        minWidth: 0,
        bgcolor: '#0D0D0D',
        backgroundImage: 'linear-gradient(180deg, #121212 0%, #0A0A0A 100%)',
        border: '1px solid rgba(255,255,255,0.06)',
        boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.05)',
        p: 2.5,
        borderRadius: 2,
        display: 'flex',
        flexDirection: 'column',
        transition: 'all 0.3s cubic-bezier(0.4, 0, 0.2, 1)',
        cursor: 'default',
        '&:hover': {
          borderColor: alpha(color, 0.4),
          transform: 'translateY(-2px)',
          boxShadow: `0 12px 30px rgba(0,0,0,0.5), inset 0 1px 0 ${alpha(color, 0.1)}`,
        },
      }}
    >
      <Typography
        sx={{
          fontWeight: 800,
          fontSize: '0.65rem',
          color: alpha('#fff', 0.5),
          letterSpacing: '0.05em',
          textTransform: 'uppercase',
          mb: 2,
        }}
      >
        {title}
      </Typography>
      <Box sx={{ mb: 1 }}>
        <Typography
          sx={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: '2.5rem',
            fontWeight: 500,
            color: value > 0 ? '#fff' : alpha('#fff', 0.15),
            lineHeight: 1,
          }}
        >
          {value.toString().padStart(2, '0')}
        </Typography>
      </Box>
      <Box sx={{ mt: 'auto' }}>
        <Stack direction="row" sx={{ justifyContent: 'space-between', mb: 1 }}>
          <Typography
            sx={{
              fontSize: '0.55rem',
              fontWeight: 800,
              color: alpha(color, 0.85),
              letterSpacing: '0.02em',
            }}
          >
            {subValue}
          </Typography>
        </Stack>
        <LinearProgress
          variant="determinate"
          value={percent || 0}
          sx={{
            height: 2,
            bgcolor: 'rgba(255,255,255,0.04)',
            borderRadius: 1,
            '& .MuiLinearProgress-bar': { bgcolor: color, opacity: 0.85 },
          }}
        />
      </Box>
    </Box>
  );
}
