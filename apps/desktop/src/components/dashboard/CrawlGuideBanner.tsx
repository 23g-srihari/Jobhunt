import { Box, Button, LinearProgress, Stack, Typography, alpha } from '@mui/material';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import RadioButtonUncheckedIcon from '@mui/icons-material/RadioButtonUnchecked';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import StopIcon from '@mui/icons-material/Stop';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import RocketLaunchIcon from '@mui/icons-material/RocketLaunch';
import AutoModeIcon from '@mui/icons-material/AutoMode';
import WarningAmberIcon from '@mui/icons-material/WarningAmber';
import { useNavigate } from 'react-router-dom';
import { PipelinePhase, StartReadinessResponse } from '@/services/collectionService';

export interface CrawlGuideBannerProps {
  readiness: StartReadinessResponse | null;
  isHunting: boolean;
  isRunning: boolean;
  isStopping: boolean;
  isActionPending: boolean;
  activePhase: PipelinePhase;
  activeMode: string;
  statusHint?: string | null;
  onStartBootstrap: () => void;
  onStartIncremental: () => void;
  onStopPipeline: () => void;
}

const ACCENT = '#FF4D00';
const SUCCESS = '#22C55E';
const WARN = '#F59E0B';
const MUTED = '#888888';

const PHASE_STEPS: Array<{ key: PipelinePhase; label: string }> = [
  { key: 'CRAWLING', label: '1. 15-Day Board Crawl' },
  { key: 'ENRICHING', label: '2. Description Enrich' },
  { key: 'AI_MATCHING', label: '3. AI Resume Match' },
];

function getPhaseIndex(phase: PipelinePhase): number {
  if (phase === 'CRAWLING') return 0;
  if (phase === 'ENRICHING') return 1;
  if (phase === 'AI_MATCHING') return 2;
  return -1;
}

export function CrawlGuideBanner({
  readiness,
  isHunting,
  isRunning,
  isStopping,
  isActionPending,
  activePhase,
  activeMode,
  statusHint,
  onStartBootstrap,
  onStartIncremental,
  onStopPipeline,
}: CrawlGuideBannerProps) {
  const navigate = useNavigate();

  if (!readiness) {
    return null;
  }

  const hasResume = readiness.total_resumes >= 1 && readiness.total_resumes <= 4;
  const hasBatches = readiness.active_batches >= 1;
  const setupBlocked = !readiness.can_start;
  const isBootstrapRunning = isRunning && activeMode === 'BOOTSTRAP';
  const isIncrementalRunning = isRunning && activeMode !== 'BOOTSTRAP';

  // 1. Setup Incomplete: Guided 3-step checklist
  if (setupBlocked) {
    return (
      <Box
        sx={{
          bgcolor: '#0A0A0A',
          border: `1px solid ${alpha(ACCENT, 0.35)}`,
          borderRadius: 1,
          p: { xs: 2, md: 2.5 },
        }}
      >
        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          justifyContent="space-between"
          alignItems={{ xs: 'flex-start', sm: 'center' }}
          spacing={1}
          sx={{ mb: 2 }}
        >
          <Box>
            <Typography
              sx={{
                fontFamily: "'Chakra Petch', sans-serif",
                fontWeight: 800,
                fontSize: '0.95rem',
                letterSpacing: '0.06em',
                color: '#FFFFFF',
              }}
            >
              SYSTEM SETUP GUIDE — COMPLETE TO START 15-DAY BOOTSTRAP
            </Typography>
            <Typography variant="caption" sx={{ color: MUTED, display: 'block', mt: 0.25 }}>
              Configure your resume and target job roles first, then run your initial 15-day history crawl.
            </Typography>
          </Box>
          <Typography
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.68rem',
              fontWeight: 800,
              color: ACCENT,
              px: 1.25,
              py: 0.5,
              border: `1px solid ${alpha(ACCENT, 0.4)}`,
              bgcolor: alpha(ACCENT, 0.08),
              flexShrink: 0,
            }}
          >
            STEP 1 OF 3 · SETUP
          </Typography>
        </Stack>

        {readiness.missing_requirements.length > 0 && (
          <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 2 }}>
            <WarningAmberIcon sx={{ fontSize: 16, color: WARN }} />
            <Typography
              variant="caption"
              sx={{ color: WARN, fontFamily: "'JetBrains Mono', monospace" }}
            >
              {readiness.missing_requirements.join(' ')}
            </Typography>
          </Stack>
        )}

        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: { xs: '1fr', md: 'repeat(3, minmax(0, 1fr))' },
            gap: 1.5,
          }}
        >
          <SetupStepCard
            done={hasResume}
            stepNumber={1}
            title="Upload Resume"
            detail={
              hasResume
                ? `${readiness.total_resumes}/4 resume slot(s) active`
                : 'Required: Upload 1–4 markdown resumes'
            }
            actionLabel={hasResume ? 'Manage Resumes' : 'Upload Resume'}
            onAction={() => navigate('/profile')}
          />
          <SetupStepCard
            done={hasBatches}
            stepNumber={2}
            title="Add Target Role"
            detail={
              hasBatches
                ? `${readiness.active_batches} active keyword batch(es) ready`
                : 'Required: Add at least 1 active role & location'
            }
            actionLabel={hasBatches ? 'Edit Target Roles' : 'Add Target Role'}
            onAction={() => navigate('/profile')}
          />
          <SetupStepCard
            done={readiness.has_ai_key}
            stepNumber={3}
            title="OpenRouter AI Key"
            detail={
              readiness.has_ai_key
                ? 'API key configured for AI scoring'
                : 'Recommended: Add key in Settings for AI matching'
            }
            actionLabel={readiness.has_ai_key ? 'AI Settings' : 'Add AI Key'}
            optional={!readiness.has_ai_key}
            onAction={() => navigate('/settings')}
          />
        </Box>
      </Box>
    );
  }

  // 2. Bootstrap Currently Running (Crawl -> Enrich -> AI Match)
  if (isBootstrapRunning) {
    const activeIdx = getPhaseIndex(activePhase);
    return (
      <Box
        sx={{
          bgcolor: '#0A0A0A',
          border: `1px solid ${alpha(ACCENT, 0.45)}`,
          borderRadius: 1,
          p: { xs: 2, md: 2.5 },
        }}
      >
        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          justifyContent="space-between"
          alignItems={{ xs: 'flex-start', sm: 'center' }}
          spacing={1.5}
          sx={{ mb: 1.75 }}
        >
          <Box>
            <Stack direction="row" spacing={1} alignItems="center">
              <RocketLaunchIcon sx={{ fontSize: 18, color: ACCENT }} />
              <Typography
                sx={{
                  fontFamily: "'Chakra Petch', sans-serif",
                  fontWeight: 800,
                  fontSize: '0.95rem',
                  letterSpacing: '0.06em',
                  color: '#FFFFFF',
                }}
              >
                {isStopping
                  ? 'STOPPING 15-DAY BOOTSTRAP PIPELINE...'
                  : '15-DAY BOOTSTRAP CRAWL IN PROGRESS'}
              </Typography>
            </Stack>
            <Typography
              variant="caption"
              sx={{ color: '#B0B0B0', display: 'block', mt: 0.4, fontFamily: "'JetBrains Mono', monospace" }}
            >
              {statusHint ||
                `Syncing ${readiness.total_units} search batch(es) across LinkedIn, Indeed & Naukri.`}
            </Typography>
          </Box>

          <Button
            size="small"
            variant="outlined"
            startIcon={<StopIcon sx={{ fontSize: 15 }} />}
            disabled={isStopping || isActionPending}
            onClick={onStopPipeline}
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontWeight: 800,
              fontSize: '0.72rem',
              borderRadius: 0,
              color: '#EF4444',
              borderColor: alpha('#EF4444', 0.5),
              '&:hover': {
                borderColor: '#EF4444',
                bgcolor: alpha('#EF4444', 0.08),
              },
            }}
          >
            {isStopping ? 'STOPPING...' : 'STOP BOOTSTRAP'}
          </Button>
        </Stack>

        <LinearProgress
          sx={{
            height: 4,
            mb: 1.75,
            bgcolor: 'rgba(255,255,255,0.08)',
            '& .MuiLinearProgress-bar': { bgcolor: isStopping ? WARN : ACCENT },
          }}
        />

        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: { xs: '1fr', sm: 'repeat(3, minmax(0, 1fr))' },
            gap: 1.25,
          }}
        >
          {PHASE_STEPS.map((step, idx) => {
            const isDone = activeIdx > idx;
            const isCurrent = activeIdx === idx;
            const borderCol = isDone
              ? alpha(SUCCESS, 0.45)
              : isCurrent
                ? alpha(ACCENT, 0.65)
                : 'rgba(255,255,255,0.08)';
            const textCol = isDone ? SUCCESS : isCurrent ? '#FFFFFF' : MUTED;
            return (
              <Box
                key={step.key}
                sx={{
                  px: 1.5,
                  py: 1,
                  border: `1px solid ${borderCol}`,
                  bgcolor: isCurrent ? alpha(ACCENT, 0.08) : 'rgba(255,255,255,0.02)',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 1,
                }}
              >
                {isDone ? (
                  <CheckCircleOutlineIcon sx={{ fontSize: 15, color: SUCCESS }} />
                ) : (
                  <RadioButtonUncheckedIcon
                    sx={{ fontSize: 15, color: isCurrent ? ACCENT : MUTED }}
                  />
                )}
                <Typography
                  sx={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.7rem',
                    fontWeight: isCurrent || isDone ? 800 : 500,
                    color: textCol,
                  }}
                >
                  {step.label}
                </Typography>
              </Box>
            );
          })}
        </Box>
      </Box>
    );
  }

  // 3. Setup Complete, Bootstrap Pending or Partial (e.g. first run or new target role added)
  if (!readiness.is_bootstrap_complete) {
    const isPartial = readiness.bootstrapped_units > 0;
    return (
      <Box
        sx={{
          bgcolor: '#0A0A0A',
          border: `1px solid ${alpha(WARN, 0.4)}`,
          borderRadius: 1,
          p: { xs: 2, md: 2.5 },
        }}
      >
        <Stack
          direction={{ xs: 'column', md: 'row' }}
          justifyContent="space-between"
          alignItems={{ xs: 'flex-start', md: 'center' }}
          spacing={2}
        >
          <Box sx={{ flex: 1 }}>
            <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 0.5 }}>
              <RocketLaunchIcon sx={{ fontSize: 18, color: WARN }} />
              <Typography
                sx={{
                  fontFamily: "'Chakra Petch', sans-serif",
                  fontWeight: 800,
                  fontSize: '0.95rem',
                  letterSpacing: '0.06em',
                  color: '#FFFFFF',
                }}
              >
                {isPartial
                  ? `BOOTSTRAP NEEDED FOR ${readiness.pending_bootstrap_units} NEW / INCOMPLETE BATCH(ES)`
                  : 'STEP 2 OF 3 · RUN INITIAL 15-DAY BOOTSTRAP CRAWL'}
              </Typography>
            </Stack>
            <Typography variant="body2" sx={{ color: '#B8B8B8', fontSize: '0.8rem', lineHeight: 1.5 }}>
              {isPartial
                ? `${readiness.bootstrapped_units}/${readiness.total_units} search batch(es) completed bootstrap. Run bootstrap crawl to collect 15-day history for the remaining ${readiness.pending_bootstrap_units} batch(es).`
                : `Resumes (${readiness.total_resumes}/4) and active batches (${readiness.total_units}) are ready. Run the 15-day bootstrap crawl first to populate your pipeline before enabling daily incremental runs.`}
            </Typography>
            {!readiness.has_ai_key && (
              <Stack direction="row" spacing={1} alignItems="center" sx={{ mt: 1 }}>
                <WarningAmberIcon sx={{ fontSize: 15, color: WARN }} />
                <Typography variant="caption" sx={{ color: WARN }}>
                  OpenRouter AI Key not configured yet — jobs will be scraped & enriched, or add your key first for AI match scoring.
                </Typography>
                <Button
                  size="small"
                  onClick={() => navigate('/settings')}
                  sx={{
                    minWidth: 'auto',
                    p: 0,
                    fontSize: '0.7rem',
                    fontFamily: "'JetBrains Mono', monospace",
                    color: '#FFFFFF',
                    textDecoration: 'underline',
                  }}
                >
                  Open Settings
                </Button>
              </Stack>
            )}
            {isHunting && (
              <Typography
                variant="caption"
                sx={{
                  display: 'block',
                  mt: 0.75,
                  color: MUTED,
                  fontFamily: "'JetBrains Mono', monospace",
                }}
              >
                Incremental scheduler is active — new batches will automatically bootstrap at the next slot, or click Stop above to run bootstrap immediately.
              </Typography>
            )}
          </Box>

          {!isHunting && (
            <Button
              variant="contained"
              size="medium"
              startIcon={<PlayArrowIcon />}
              disabled={isActionPending || isRunning}
              onClick={onStartBootstrap}
              sx={{
                bgcolor: ACCENT,
                color: '#FFFFFF',
                fontFamily: "'JetBrains Mono', monospace",
                fontWeight: 800,
                fontSize: '0.75rem',
                borderRadius: 0,
                px: 2.5,
                py: 1,
                flexShrink: 0,
                '&:hover': { bgcolor: '#E04400' },
              }}
            >
              {isActionPending ? 'STARTING...' : 'START BOOTSTRAP CRAWL (15-DAY)'}
            </Button>
          )}
        </Stack>
      </Box>
    );
  }

  // 4. Bootstrap Complete! Guide user to Start Incremental Crawl
  if (!isHunting && !isIncrementalRunning) {
    return (
      <Box
        sx={{
          bgcolor: '#0A0A0A',
          border: `1px solid ${alpha(SUCCESS, 0.45)}`,
          borderRadius: 1,
          p: { xs: 2, md: 2.25 },
        }}
      >
        <Stack
          direction={{ xs: 'column', md: 'row' }}
          justifyContent="space-between"
          alignItems={{ xs: 'flex-start', md: 'center' }}
          spacing={2}
        >
          <Box>
            <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 0.4 }}>
              <CheckCircleOutlineIcon sx={{ fontSize: 18, color: SUCCESS }} />
              <Typography
                sx={{
                  fontFamily: "'Chakra Petch', sans-serif",
                  fontWeight: 800,
                  fontSize: '0.95rem',
                  letterSpacing: '0.06em',
                  color: SUCCESS,
                }}
              >
                BOOTSTRAP CRAWL DONE ({readiness.bootstrapped_units}/{readiness.total_units} BATCHES SYNCED)
              </Typography>
            </Stack>
            <Typography variant="body2" sx={{ color: '#CCCCCC', fontSize: '0.8rem' }}>
              Your 15-day history crawl is complete. Start the automated Incremental Crawl to monitor new postings across daily slots.
            </Typography>
          </Box>

          <Button
            variant="contained"
            size="medium"
            startIcon={<AutoModeIcon />}
            disabled={isActionPending}
            onClick={onStartIncremental}
            sx={{
              bgcolor: SUCCESS,
              color: '#06120B',
              fontFamily: "'JetBrains Mono', monospace",
              fontWeight: 900,
              fontSize: '0.75rem',
              borderRadius: 0,
              px: 2.5,
              py: 1,
              flexShrink: 0,
              '&:hover': { bgcolor: '#16A34A' },
            }}
          >
            {isActionPending ? 'STARTING...' : 'START INCREMENTAL CRAWL'}
          </Button>
        </Stack>
      </Box>
    );
  }

  // 5. Incremental Scheduler is Active and Bootstrap is Complete -> TelemetryBar handles controls cleanly
  return null;
}

function SetupStepCard({
  done,
  stepNumber,
  title,
  detail,
  actionLabel,
  optional = false,
  onAction,
}: {
  done: boolean;
  stepNumber: number;
  title: string;
  detail: string;
  actionLabel: string;
  optional?: boolean;
  onAction: () => void;
}) {
  const borderColor = done
    ? alpha(SUCCESS, 0.35)
    : optional
      ? 'rgba(255,255,255,0.12)'
      : alpha(ACCENT, 0.4);

  return (
    <Box
      sx={{
        p: 1.5,
        border: `1px solid ${borderColor}`,
        bgcolor: done ? alpha(SUCCESS, 0.04) : 'rgba(255,255,255,0.02)',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        gap: 1.25,
      }}
    >
      <Box>
        <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 0.5 }}>
          {done ? (
            <CheckCircleOutlineIcon sx={{ fontSize: 16, color: SUCCESS }} />
          ) : (
            <RadioButtonUncheckedIcon sx={{ fontSize: 16, color: optional ? WARN : ACCENT }} />
          )}
          <Typography
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.74rem',
              fontWeight: 800,
              color: done ? SUCCESS : '#FFFFFF',
            }}
          >
            {stepNumber}. {title.toUpperCase()}
          </Typography>
        </Stack>
        <Typography variant="caption" sx={{ color: '#A3A3A3', display: 'block', lineHeight: 1.4 }}>
          {detail}
        </Typography>
      </Box>

      <Button
        size="small"
        variant={done ? 'text' : 'outlined'}
        endIcon={<ArrowForwardIcon sx={{ fontSize: 14 }} />}
        onClick={onAction}
        sx={{
          alignSelf: 'flex-start',
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: '0.68rem',
          fontWeight: 700,
          borderRadius: 0,
          color: done ? MUTED : '#FFFFFF',
          borderColor: done ? 'transparent' : 'rgba(255,255,255,0.22)',
          px: done ? 0 : 1.25,
          '&:hover': {
            borderColor: '#FFFFFF',
            color: '#FFFFFF',
          },
        }}
      >
        {actionLabel}
      </Button>
    </Box>
  );
}
