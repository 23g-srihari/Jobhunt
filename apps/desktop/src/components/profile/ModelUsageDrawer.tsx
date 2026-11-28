import { useEffect, useMemo, useState } from 'react';
import {
  alpha,
  Box,
  Button,
  Chip,
  CircularProgress,
  Drawer,
  IconButton,
  Tooltip,
  Typography,
} from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';
import BoltRoundedIcon from '@mui/icons-material/BoltRounded';
import TokenIcon from '@mui/icons-material/Token';
import SwapHorizIcon from '@mui/icons-material/SwapHoriz';
import RefreshIcon from '@mui/icons-material/Refresh';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import LockOpenRoundedIcon from '@mui/icons-material/LockOpenRounded';
import PauseCircleOutlineRoundedIcon from '@mui/icons-material/PauseCircleOutlineRounded';
import PlayCircleOutlineRoundedIcon from '@mui/icons-material/PlayCircleOutlineRounded';
import {
  MatchingTokenUsageResponse,
  ModelUsageItem,
  TokenUsagePeriod,
} from '@/services/matchingService';

export type UsageWindowKey = 'daily' | 'monthly' | 'yearly' | 'all_time';

const WINDOW_TABS: { key: UsageWindowKey; label: string; subtitle: string }[] = [
  { key: 'daily', label: 'DAILY', subtitle: 'Today (UTC)' },
  { key: 'monthly', label: 'MONTHLY', subtitle: 'This month' },
  { key: 'yearly', label: 'YEARLY', subtitle: 'This year' },
  { key: 'all_time', label: 'ALL TIME', subtitle: 'Lifetime' },
];

const EMPTY_PERIOD: TokenUsagePeriod = {
  input_tokens: 0,
  cached_tokens: 0,
  output_tokens: 0,
  total_tokens: 0,
  requests: 0,
  cost_usd: 0,
  by_model: [],
};

const ACCENT = '#FF4D00';
const BORDER = 'rgba(255, 255, 255, 0.08)';
const TEXT_SEC = '#888888';

function formatCount(value: number): string {
  return value.toLocaleString();
}

function formatUsd(value: number): string {
  if (!value || value <= 0) return '$0.00';
  if (value < 0.01) return `$${value.toFixed(4)}`;
  return `$${value.toFixed(2)}`;
}

function formatSyncTime(iso?: string | null): string {
  if (!iso) return '—';
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return '—';
  return parsed.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

function splitModelId(modelId: string): { provider: string; slug: string } {
  const idx = modelId.indexOf('/');
  if (idx <= 0) return { provider: 'OPENROUTER', slug: modelId };
  return {
    provider: modelId.slice(0, idx).toUpperCase(),
    slug: modelId.slice(idx + 1),
  };
}

interface ModelUsageDrawerProps {
  open: boolean;
  onClose: () => void;
  usage: MatchingTokenUsageResponse | null;
  initialWindow: UsageWindowKey;
  onRefresh?: () => void;
  onUnlockBudget?: () => Promise<void>;
  loading?: boolean;
  unlocking?: boolean;
  onToggleFreeOnly?: (nextFreeOnly: boolean) => Promise<void>;
  togglingFreeOnly?: boolean;
}

export default function ModelUsageDrawer({
  open,
  onClose,
  usage,
  initialWindow,
  onRefresh,
  onUnlockBudget,
  loading = false,
  unlocking = false,
  onToggleFreeOnly,
  togglingFreeOnly = false,
}: ModelUsageDrawerProps) {
  const [selectedWindow, setSelectedWindow] = useState<UsageWindowKey>(initialWindow);

  useEffect(() => {
    if (open) {
      setSelectedWindow(initialWindow);
    }
  }, [open, initialWindow]);

  const activePeriod: TokenUsagePeriod = usage?.[selectedWindow] ?? EMPTY_PERIOD;
  const activeTabMeta = WINDOW_TABS.find((t) => t.key === selectedWindow) ?? WINDOW_TABS[0];
  const byModel: ModelUsageItem[] = activePeriod.by_model ?? [];
  const credits = usage?.openrouter_credits ?? null;
  const configuredModel = usage?.selected_model?.trim() || '';
  const syncTimestamp = usage?.synced_at || usage?.last_recorded_at || null;

  const spendCap = usage?.paid_spend_cap_usd ?? 10;
  const cycleSpend = usage?.cycle_spend_usd ?? usage?.lifetime_spend_usd ?? usage?.all_time?.cost_usd ?? 0;
  const freeOnlyLocked = Boolean(usage?.free_only_locked);
  const manualFreeOnly = Boolean(usage?.manual_free_only);
  const spendCapLocked = usage?.spend_cap_locked ?? (freeOnlyLocked && !manualFreeOnly);
  const walletBalance = credits?.account_balance_usd;

  const summary = useMemo(() => {
    let freeReqs = 0;
    let paidReqs = 0;
    for (const row of byModel) {
      if (row.is_free) freeReqs += row.requests;
      else paidReqs += row.requests;
    }
    const totalReqs = Math.max(1, freeReqs + paidReqs);
    const freePct = Math.round((freeReqs / totalReqs) * 100);
    const cachePct =
      activePeriod.input_tokens > 0
        ? Math.min(100, Math.round((activePeriod.cached_tokens / activePeriod.input_tokens) * 100))
        : 0;
    return { freeReqs, paidReqs, freePct, paidPct: 100 - freePct, cachePct };
  }, [byModel, activePeriod.input_tokens, activePeriod.cached_tokens]);

  const spendGuardSub = spendCapLocked
    ? 'SPEND CAP LOCKED (:free · max 3 workers)'
    : manualFreeOnly
      ? 'MANUAL FREE-ONLY (:free · jitter retry)'
      : walletBalance !== null && walletBalance !== undefined
        ? `Credits ${formatUsd(walletBalance)} · :free @ $${spendCap}`
        : `Locks to :free only at $${spendCap}`;

  return (
    <Drawer
      anchor="right"
      open={open}
      onClose={onClose}
      sx={{ zIndex: 1400 }}
      slotProps={{
        backdrop: {
          sx: { backdropFilter: 'blur(8px)', backgroundColor: 'rgba(0,0,0,0.75)' },
        },
        paper: {
          sx: {
            width: { xs: '100%', sm: 580 },
            maxWidth: '96vw',
            backgroundColor: '#050505',
            borderLeft: '1px solid #1C1C1C',
            display: 'flex',
            flexDirection: 'column',
          },
        },
      }}
    >
      {/* Sticky Drawer Header */}
      <Box
        sx={{
          p: 2.5,
          borderBottom: `1px solid ${BORDER}`,
          backgroundColor: '#09090B',
          display: 'flex',
          flexDirection: 'column',
          gap: 1.5,
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25 }}>
            <Box
              sx={{
                width: 34,
                height: 34,
                borderRadius: 1,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                backgroundColor: alpha(ACCENT, 0.12),
                border: `1px solid ${alpha(ACCENT, 0.35)}`,
                color: ACCENT,
              }}
            >
              <TokenIcon sx={{ fontSize: 18 }} />
            </Box>
            <Box>
              <Typography
                sx={{
                  fontFamily: "'Chakra Petch', sans-serif",
                  fontWeight: 800,
                  fontSize: '0.98rem',
                  letterSpacing: '0.06em',
                  color: '#FFFFFF',
                }}
              >
                OPENROUTER MODEL TELEMETRY
              </Typography>
              <Typography
                sx={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.62rem',
                  color: TEXT_SEC,
                }}
              >
                {activeTabMeta.subtitle} · Exact OpenRouter completion & spend data
              </Typography>
            </Box>
          </Box>

          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
            {onRefresh && (
              <Tooltip title="Sync OpenRouter telemetry now">
                <span>
                  <IconButton
                    onClick={onRefresh}
                    disabled={loading}
                    size="small"
                    aria-label="Refresh model telemetry"
                    sx={{
                      color: TEXT_SEC,
                      border: `1px solid ${BORDER}`,
                      '&:hover': { color: ACCENT, borderColor: alpha(ACCENT, 0.4) },
                    }}
                  >
                    {loading ? <CircularProgress size={14} sx={{ color: ACCENT }} /> : <RefreshIcon sx={{ fontSize: 16 }} />}
                  </IconButton>
                </span>
              </Tooltip>
            )}
            <IconButton
              onClick={onClose}
              size="small"
              aria-label="Close model usage drawer"
              sx={{
                color: TEXT_SEC,
                border: `1px solid ${BORDER}`,
                '&:hover': { color: '#FFFFFF', borderColor: 'rgba(255,255,255,0.25)' },
              }}
            >
              <CloseIcon sx={{ fontSize: 18 }} />
            </IconButton>
          </Box>
        </Box>

        {/* Active Settings Model + Live Sync Strip */}
        <Box
          sx={{
            p: 1.25,
            borderRadius: 1.25,
            backgroundColor: '#050507',
            border: `1px solid ${BORDER}`,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 1,
          }}
        >
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
            <Typography
              sx={{
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.58rem',
                fontWeight: 800,
                color: TEXT_SEC,
                letterSpacing: '0.06em',
              }}
            >
              ACTIVE CONFIG:
            </Typography>
            <Chip
              size="small"
              label={configuredModel || 'Loading...'}
              sx={{
                height: 20,
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.6rem',
                fontWeight: 700,
                bgcolor: 'rgba(255, 77, 0, 0.1)',
                color: ACCENT,
                border: '1px solid rgba(255, 77, 0, 0.28)',
              }}
            />
            {spendCapLocked ? (
              <Chip
                size="small"
                label={`FREE-ONLY ($${spendCap} CAP)`}
                sx={{
                  height: 20,
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.56rem',
                  fontWeight: 800,
                  bgcolor: 'rgba(245, 158, 11, 0.14)',
                  color: '#FBBF24',
                  border: '1px solid rgba(245, 158, 11, 0.35)',
                }}
              />
            ) : manualFreeOnly ? (
              <Chip
                size="small"
                label="FREE-ONLY (MANUAL)"
                sx={{
                  height: 20,
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.56rem',
                  fontWeight: 800,
                  bgcolor: 'rgba(34, 197, 94, 0.14)',
                  color: '#22C55E',
                  border: '1px solid rgba(34, 197, 94, 0.35)',
                }}
              />
            ) : usage?.hybrid_mode_enabled ? (
              <Chip
                size="small"
                label="HYBRID"
                sx={{
                  height: 20,
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.56rem',
                  fontWeight: 800,
                  bgcolor: 'rgba(34, 197, 94, 0.1)',
                  color: '#22C55E',
                  border: '1px solid rgba(34, 197, 94, 0.28)',
                }}
              />
            ) : null}
          </Box>

          {syncTimestamp && (
            <Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.6 }}>
              <Box
                sx={{
                  width: 6,
                  height: 6,
                  borderRadius: '50%',
                  bgcolor: '#22C55E',
                  boxShadow: '0 0 6px #22C55E',
                }}
              />
              <Typography
                sx={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.6rem',
                  color: '#A1A1AA',
                }}
              >
                SYNCED {formatSyncTime(syncTimestamp)}
              </Typography>
            </Box>
          )}
        </Box>

        {/* Window Tabs + Spend Summary */}
        <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 1 }}>
          <Box
            sx={{
              display: 'inline-flex',
              p: 0.35,
              borderRadius: 1,
              backgroundColor: '#040405',
              border: `1px solid ${BORDER}`,
              gap: 0.35,
            }}
          >
            {WINDOW_TABS.map((tab) => {
              const active = selectedWindow === tab.key;
              return (
                <Box
                  key={tab.key}
                  onClick={() => setSelectedWindow(tab.key)}
                  sx={{
                    px: 1.25,
                    py: 0.5,
                    borderRadius: 0.75,
                    cursor: 'pointer',
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.62rem',
                    fontWeight: 800,
                    letterSpacing: '0.06em',
                    backgroundColor: active ? ACCENT : 'transparent',
                    color: active ? '#FFFFFF' : TEXT_SEC,
                    '&:hover': {
                      color: '#FFFFFF',
                      backgroundColor: active ? ACCENT : 'rgba(255,255,255,0.05)',
                    },
                  }}
                >
                  {tab.label}
                </Box>
              );
            })}
          </Box>

          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Chip
              size="small"
              label={`${formatCount(activePeriod.requests)} eval${activePeriod.requests === 1 ? '' : 's'}`}
              sx={{
                height: 22,
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.64rem',
                fontWeight: 700,
                bgcolor: 'rgba(255,255,255,0.05)',
                color: '#E4E4E7',
                border: `1px solid ${BORDER}`,
              }}
            />
            <Chip
              size="small"
              label={formatUsd(activePeriod.cost_usd)}
              sx={{
                height: 22,
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.64rem',
                fontWeight: 800,
                bgcolor: 'rgba(251, 191, 36, 0.1)',
                color: '#FBBF24',
                border: '1px solid rgba(251, 191, 36, 0.25)',
              }}
            />
          </Box>
        </Box>
      </Box>

      {/* Scrollable Body */}
      <Box sx={{ flex: 1, overflowY: 'auto', p: 2.5, display: 'flex', flexDirection: 'column', gap: 1.75 }}>
        {/* 3-Card Live Spend Guard, Evaluations & KV Cache Strip */}
        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
            gap: 1.25,
          }}
        >
          <Box
            sx={{
              p: 1.35,
              borderRadius: 1.25,
              backgroundColor: '#0A0A0D',
              border: `1px solid ${
                spendCapLocked
                  ? 'rgba(245, 158, 11, 0.35)'
                  : manualFreeOnly
                    ? 'rgba(34, 197, 94, 0.35)'
                    : BORDER
              }`,
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
            }}
          >
            <Box>
              <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.55rem', fontWeight: 800, color: TEXT_SEC, letterSpacing: '0.06em', mb: 0.4 }}>
                ${spendCap} CYCLE GUARD
              </Typography>
              <Typography
                sx={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.88rem',
                  fontWeight: 800,
                  color: spendCapLocked ? '#FBBF24' : manualFreeOnly ? '#22C55E' : '#FBBF24',
                  mb: 0.25,
                }}
              >
                {formatUsd(cycleSpend)} / {formatUsd(spendCap)}
              </Typography>
              <Typography
                sx={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.54rem',
                  color: spendCapLocked ? '#FBBF24' : manualFreeOnly ? '#22C55E' : '#71717A',
                }}
              >
                {spendGuardSub}
              </Typography>
            </Box>
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.65, mt: 0.9 }}>
              {spendCapLocked && onUnlockBudget && (
                <Tooltip title={`Manual unlock only — click after topping up OpenRouter credits to start a fresh $${spendCap.toFixed(2)} paid cycle`}>
                  <span>
                    <Button
                      size="small"
                      variant="outlined"
                      fullWidth
                      disabled={unlocking}
                      onClick={() => void onUnlockBudget()}
                      startIcon={
                        unlocking ? (
                          <CircularProgress size={11} sx={{ color: '#FBBF24' }} />
                        ) : (
                          <LockOpenRoundedIcon sx={{ fontSize: 12 }} />
                        )
                      }
                      sx={{
                        py: 0.35,
                        px: 0.75,
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: '0.55rem',
                        fontWeight: 800,
                        color: '#FBBF24',
                        borderColor: 'rgba(251, 191, 36, 0.4)',
                        backgroundColor: 'rgba(251, 191, 36, 0.08)',
                        '&:hover': {
                          borderColor: '#FBBF24',
                          backgroundColor: 'rgba(251, 191, 36, 0.16)',
                        },
                      }}
                    >
                      {unlocking ? 'UNLOCKING...' : `UNLOCK $${spendCap} BUDGET`}
                    </Button>
                  </span>
                </Tooltip>
              )}
              {onToggleFreeOnly && (
                <Button
                  size="small"
                  variant="outlined"
                  fullWidth
                  disabled={togglingFreeOnly}
                  onClick={() => void onToggleFreeOnly(!manualFreeOnly)}
                  startIcon={
                    togglingFreeOnly ? (
                      <CircularProgress size={11} sx={{ color: '#22C55E' }} />
                    ) : manualFreeOnly ? (
                      <PlayCircleOutlineRoundedIcon sx={{ fontSize: 12 }} />
                    ) : (
                      <PauseCircleOutlineRoundedIcon sx={{ fontSize: 12 }} />
                    )
                  }
                  sx={{
                    py: 0.35,
                    px: 0.75,
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.55rem',
                    fontWeight: 800,
                    color: '#22C55E',
                    borderColor: 'rgba(34, 197, 94, 0.38)',
                    backgroundColor: manualFreeOnly ? 'rgba(34, 197, 94, 0.14)' : 'rgba(34, 197, 94, 0.06)',
                    '&:hover': {
                      borderColor: '#22C55E',
                      backgroundColor: 'rgba(34, 197, 94, 0.2)',
                    },
                  }}
                >
                  {manualFreeOnly ? 'RESUME PAID' : 'STOP PAID MODELS'}
                </Button>
              )}
            </Box>
          </Box>

          <Box
            sx={{
              p: 1.35,
              borderRadius: 1.25,
              backgroundColor: '#0A0A0D',
              border: `1px solid ${BORDER}`,
            }}
          >
            <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.55rem', fontWeight: 800, color: TEXT_SEC, letterSpacing: '0.06em', mb: 0.4 }}>
              EVALUATIONS
            </Typography>
            <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.92rem', fontWeight: 800, color: '#60A5FA', mb: 0.25 }}>
              {formatCount(activePeriod.requests)} eval{activePeriod.requests === 1 ? '' : 's'}
            </Typography>
            <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.56rem', color: '#71717A' }}>
              {summary.freeReqs} free · {summary.paidReqs} paid
            </Typography>
          </Box>

          <Box
            sx={{
              p: 1.35,
              borderRadius: 1.25,
              backgroundColor: '#0A0A0D',
              border: `1px solid ${BORDER}`,
            }}
          >
            <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.55rem', fontWeight: 800, color: TEXT_SEC, letterSpacing: '0.06em', mb: 0.4 }}>
              KV PREFIX CACHE
            </Typography>
            <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.92rem', fontWeight: 800, color: '#2DD4BF', mb: 0.25 }}>
              {summary.cachePct}% saved
            </Typography>
            <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.56rem', color: '#71717A' }}>
              {formatCount(activePeriod.cached_tokens)} cached tok
            </Typography>
          </Box>
        </Box>

        {/* Free vs Paid Routing Split */}
        {activePeriod.requests > 0 && (
          <Box
            sx={{
              p: 1.5,
              borderRadius: 1.25,
              backgroundColor: '#0A0A0D',
              border: `1px solid ${BORDER}`,
              display: 'flex',
              flexDirection: 'column',
              gap: 0.9,
            }}
          >
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 1 }}>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                <SwapHorizIcon sx={{ fontSize: 15, color: '#22C55E' }} />
                <Typography
                  sx={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.62rem',
                    fontWeight: 800,
                    color: '#E4E4E7',
                    letterSpacing: '0.06em',
                  }}
                >
                  FREE vs PAID ROUTING SPLIT
                </Typography>
              </Box>
              <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.62rem', color: TEXT_SEC }}>
                {byModel.length} model{byModel.length === 1 ? '' : 's'} used
              </Typography>
            </Box>

            <Box sx={{ height: 4, borderRadius: 999, overflow: 'hidden', display: 'flex', bgcolor: '#18181B' }}>
              <Box sx={{ width: `${summary.freePct}%`, bgcolor: '#22C55E', transition: 'width 0.3s ease' }} />
              <Box sx={{ width: `${summary.paidPct}%`, bgcolor: '#38BDF8', transition: 'width 0.3s ease' }} />
            </Box>

            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.62rem', color: TEXT_SEC }}>
                <strong style={{ color: '#22C55E' }}>{summary.freeReqs} Free ($0)</strong> ·{' '}
                <strong style={{ color: '#38BDF8' }}>{summary.paidReqs} Paid</strong>
              </Typography>
              <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.58rem', color: '#71717A' }}>
                ■ Fresh Input · <span style={{ color: '#2DD4BF' }}>■ KV Cached</span> ·{' '}
                <span style={{ color: '#22C55E' }}>■ Output</span>
              </Typography>
            </Box>
          </Box>
        )}

        {/* Per-Model Cards */}
        {byModel.length === 0 ? (
          <Box
            sx={{
              p: 4,
              textAlign: 'center',
              borderRadius: 1.5,
              border: `1px dashed ${BORDER}`,
              backgroundColor: '#08080A',
            }}
          >
            <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.72rem', color: TEXT_SEC }}>
              No OpenRouter evaluations logged for {activeTabMeta.subtitle.toLowerCase()} yet.
            </Typography>
            {configuredModel && (
              <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.64rem', color: ACCENT, mt: 1 }}>
                {spendCapLocked
                  ? `$${spendCap.toFixed(2)} cap active — next evaluation will strictly use OpenRouter :free models`
                  : manualFreeOnly
                    ? 'Manual Free-Only active — next evaluation will strictly use OpenRouter :free models with jittered retry'
                    : `Next evaluation will route using: ${configuredModel}${usage?.hybrid_mode_enabled ? ' (after :free pool)' : ''}`}
              </Typography>
            )}
          </Box>
        ) : (
          byModel.map((row) => {
            const { provider, slug } = splitModelId(row.model);
            const isConfigured = Boolean(configuredModel) && row.model === configuredModel;
            const rowCachePct =
              row.input_tokens > 0
                ? Math.min(100, Math.round((row.cached_tokens / row.input_tokens) * 100))
                : 0;
            const tokenSharePct =
              activePeriod.total_tokens > 0
                ? Math.max(1, Math.round((row.total_tokens / activePeriod.total_tokens) * 100))
                : 0;
            const rowTotal = Math.max(1, row.total_tokens);
            const cachedBarPct = Math.round((row.cached_tokens / rowTotal) * 100);
            const uncachedInputBarPct = Math.max(
              0,
              Math.round((Math.max(0, row.input_tokens - row.cached_tokens) / rowTotal) * 100)
            );
            const outputBarPct = Math.max(0, 100 - uncachedInputBarPct - cachedBarPct);
            const avgTokensPerEval = Math.round(row.total_tokens / Math.max(1, row.requests));

            return (
              <Box
                key={row.model}
                sx={{
                  p: 1.75,
                  borderRadius: 1.5,
                  backgroundColor: '#0B0B0E',
                  border: `1px solid ${isConfigured ? alpha(ACCENT, 0.45) : BORDER}`,
                  transition: 'border-color 0.15s ease',
                  '&:hover': { borderColor: isConfigured ? ACCENT : 'rgba(255,255,255,0.2)' },
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 1.15,
                }}
              >
                {/* Model Header */}
                <Box sx={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 1 }}>
                  <Box sx={{ minWidth: 0, flex: 1 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap', mb: 0.6 }}>
                      <Typography
                        component="span"
                        sx={{
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: '0.56rem',
                          fontWeight: 800,
                          px: 0.65,
                          py: 0.15,
                          borderRadius: 0.5,
                          color: '#A1A1AA',
                          bgcolor: 'rgba(255,255,255,0.06)',
                          border: `1px solid ${BORDER}`,
                        }}
                      >
                        {provider}
                      </Typography>

                      <Typography
                        component="span"
                        sx={{
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: '0.56rem',
                          fontWeight: 800,
                          px: 0.7,
                          py: 0.15,
                          borderRadius: 0.5,
                          color: row.is_free ? '#22C55E' : '#38BDF8',
                          bgcolor: row.is_free ? 'rgba(34, 197, 94, 0.12)' : 'rgba(56, 189, 248, 0.12)',
                          border: `1px solid ${
                            row.is_free ? 'rgba(34, 197, 94, 0.3)' : 'rgba(56, 189, 248, 0.3)'
                          }`,
                        }}
                      >
                        {row.is_free ? 'FREE ($0)' : 'PAID'}
                      </Typography>

                      {isConfigured && (
                        <Box
                          sx={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: 0.35,
                            px: 0.65,
                            py: 0.15,
                            borderRadius: 0.5,
                            bgcolor: 'rgba(255, 77, 0, 0.14)',
                            border: '1px solid rgba(255, 77, 0, 0.35)',
                          }}
                        >
                          <CheckCircleOutlineIcon sx={{ fontSize: 11, color: ACCENT }} />
                          <Typography
                            sx={{
                              fontFamily: "'JetBrains Mono', monospace",
                              fontSize: '0.55rem',
                              fontWeight: 800,
                              color: ACCENT,
                            }}
                          >
                            ACTIVE IN SETTINGS
                          </Typography>
                        </Box>
                      )}

                      {row.cached_tokens > 0 && (
                        <Tooltip title="Prompt prefix tokens served from provider KV cache">
                          <Box
                            sx={{
                              display: 'inline-flex',
                              alignItems: 'center',
                              gap: 0.3,
                              px: 0.65,
                              py: 0.15,
                              borderRadius: 0.5,
                              bgcolor: 'rgba(45, 212, 191, 0.12)',
                              border: '1px solid rgba(45, 212, 191, 0.3)',
                            }}
                          >
                            <BoltRoundedIcon sx={{ fontSize: 11, color: '#2DD4BF' }} />
                            <Typography
                              sx={{
                                fontFamily: "'JetBrains Mono', monospace",
                                fontSize: '0.55rem',
                                fontWeight: 800,
                                color: '#2DD4BF',
                              }}
                            >
                              KV CACHE {rowCachePct}%
                            </Typography>
                          </Box>
                        </Tooltip>
                      )}
                    </Box>

                    <Typography
                      sx={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: '0.8rem',
                        fontWeight: 800,
                        color: '#FFFFFF',
                        wordBreak: 'break-all',
                      }}
                    >
                      {slug}
                    </Typography>
                  </Box>

                  <Typography
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.88rem',
                      fontWeight: 800,
                      color: row.is_free || row.cost_usd <= 0 ? '#22C55E' : '#FBBF24',
                      flexShrink: 0,
                    }}
                  >
                    {formatUsd(row.cost_usd)}
                  </Typography>
                </Box>

                {/* 3-Segment Token Composition Bar (Input / KV Cached / Output) */}
                <Tooltip title="Token mix: Fresh Input (blue) · KV Cached (teal) · Output (green)">
                  <Box sx={{ height: 4, borderRadius: 999, bgcolor: '#18181B', overflow: 'hidden', display: 'flex' }}>
                    <Box sx={{ width: `${uncachedInputBarPct}%`, bgcolor: '#60A5FA' }} />
                    <Box sx={{ width: `${cachedBarPct}%`, bgcolor: '#2DD4BF' }} />
                    <Box sx={{ width: `${outputBarPct}%`, bgcolor: '#22C55E' }} />
                  </Box>
                </Tooltip>

                {/* 4-Column Compact Token Metrics */}
                <Box
                  sx={{
                    display: 'grid',
                    gridTemplateColumns: 'repeat(4, minmax(0, 1fr))',
                    gap: 1,
                  }}
                >
                  {[
                    { label: 'INPUT', val: formatCount(row.input_tokens), color: '#60A5FA' },
                    {
                      label: 'KV CACHED',
                      val: formatCount(row.cached_tokens),
                      color: row.cached_tokens > 0 ? '#2DD4BF' : '#6B7280',
                    },
                    { label: 'OUTPUT', val: formatCount(row.output_tokens), color: '#22C55E' },
                    { label: 'TOTAL', val: formatCount(row.total_tokens), color: '#F4F4F5' },
                  ].map((stat) => (
                    <Box
                      key={stat.label}
                      sx={{
                        p: 0.85,
                        borderRadius: 0.9,
                        backgroundColor: '#070709',
                        border: '1px solid rgba(255,255,255,0.05)',
                      }}
                    >
                      <Typography
                        sx={{
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: '0.53rem',
                          color: TEXT_SEC,
                          letterSpacing: '0.06em',
                          mb: 0.2,
                        }}
                      >
                        {stat.label}
                      </Typography>
                      <Typography
                        sx={{
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: '0.7rem',
                          fontWeight: 800,
                          color: stat.color,
                        }}
                      >
                        {stat.val}
                      </Typography>
                    </Box>
                  ))}
                </Box>

                {/* Per-Eval Efficiency Sub-row */}
                <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 0.75 }}>
                  <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.6rem', color: TEXT_SEC }}>
                    {row.requests} eval{row.requests === 1 ? '' : 's'} · {tokenSharePct}% of window
                  </Typography>
                  <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.6rem', color: '#A1A1AA' }}>
                    AVG {formatCount(avgTokensPerEval)} tok/eval
                    {!row.is_free && row.cost_usd > 0 ? ` · ${formatUsd(row.cost_usd / Math.max(1, row.requests))}/eval` : ''}
                  </Typography>
                </Box>
              </Box>
            );
          })
        )}

        {/* Data Origin Note */}
        <Typography
          sx={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: '0.58rem',
            color: '#52525B',
            pt: 0.5,
            lineHeight: 1.5,
          }}
        >
          Every token count, KV cache hit, USD spend figure, and credit balance comes directly from OpenRouter completion payloads and /api/v1/key + /api/v1/credits.
        </Typography>
      </Box>
    </Drawer>
  );
}
