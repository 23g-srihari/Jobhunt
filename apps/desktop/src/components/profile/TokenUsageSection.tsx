import { useState } from 'react';
import {
  alpha,
  Box,
  Button,
  Chip,
  CircularProgress,
  IconButton,
  Tooltip,
  Typography,
} from '@mui/material';
import TokenIcon from '@mui/icons-material/Token';
import RefreshIcon from '@mui/icons-material/Refresh';
import ArrowUpwardRoundedIcon from '@mui/icons-material/ArrowUpwardRounded';
import ArrowDownwardRoundedIcon from '@mui/icons-material/ArrowDownwardRounded';
import BoltRoundedIcon from '@mui/icons-material/BoltRounded';
import FunctionsRoundedIcon from '@mui/icons-material/FunctionsRounded';
import AttachMoneyRoundedIcon from '@mui/icons-material/AttachMoneyRounded';
import OpenInNewRoundedIcon from '@mui/icons-material/OpenInNewRounded';
import LockOpenRoundedIcon from '@mui/icons-material/LockOpenRounded';
import ShieldRoundedIcon from '@mui/icons-material/ShieldRounded';
import PauseCircleOutlineRoundedIcon from '@mui/icons-material/PauseCircleOutlineRounded';
import PlayCircleOutlineRoundedIcon from '@mui/icons-material/PlayCircleOutlineRounded';
import BlockCard from './BlockCard';
import ModelUsageDrawer, { UsageWindowKey } from './ModelUsageDrawer';
import {
  MatchingTokenUsageResponse,
  TokenUsagePeriod,
} from '@/services/matchingService';

const WINDOW_TABS: { key: UsageWindowKey; label: string; subtitle: string }[] = [
  { key: 'daily', label: 'DAILY', subtitle: 'Today (UTC)' },
  { key: 'monthly', label: 'MONTHLY', subtitle: 'This month' },
  { key: 'yearly', label: 'YEARLY', subtitle: 'This year' },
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

function formatDateTime(iso?: string | null): string {
  if (!iso) return '—';
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return '—';
  return parsed.toLocaleString();
}

interface TokenUsageSectionProps {
  usage: MatchingTokenUsageResponse | null;
  loading: boolean;
  expanded: boolean;
  onToggle: () => void;
  onRefresh: () => void;
  onUnlockBudget?: () => Promise<void>;
  unlocking?: boolean;
  onToggleFreeOnly?: (nextFreeOnly: boolean) => Promise<void>;
  togglingFreeOnly?: boolean;
}

export default function TokenUsageSection({
  usage,
  loading,
  expanded,
  onToggle,
  onRefresh,
  onUnlockBudget,
  unlocking = false,
  onToggleFreeOnly,
  togglingFreeOnly = false,
}: TokenUsageSectionProps) {
  const [selectedWindow, setSelectedWindow] = useState<UsageWindowKey>('daily');
  const [drawerOpen, setDrawerOpen] = useState(false);

  const activePeriod: TokenUsagePeriod = usage?.[selectedWindow] ?? EMPTY_PERIOD;
  const activeTabMeta = WINDOW_TABS.find((t) => t.key === selectedWindow) ?? WINDOW_TABS[0];
  const credits = usage?.openrouter_credits ?? null;

  const configuredModel = usage?.selected_model?.trim() || '';
  const displayModel = configuredModel || usage?.last_model?.trim() || '';
  const hasDifferentLastEval =
    Boolean(configuredModel && usage?.last_model) && usage?.last_model !== configuredModel;

  const totalTokens = activePeriod.total_tokens;
  const cachedTokens = activePeriod.cached_tokens ?? 0;
  const byModel = activePeriod.by_model ?? [];
  const allTimeModelCount = usage?.all_time?.by_model?.length ?? byModel.length;
  const inputShare = totalTokens > 0 ? Math.round((activePeriod.input_tokens / totalTokens) * 100) : 0;
  const cachedTotalShare = totalTokens > 0 ? Math.min(inputShare, Math.round((cachedTokens / totalTokens) * 100)) : 0;
  const uncachedInputShare = Math.max(0, inputShare - cachedTotalShare);
  const outputShare = totalTokens > 0 ? Math.max(0, 100 - inputShare) : 0;
  const cacheHitPct =
    activePeriod.input_tokens > 0
      ? Math.min(100, Math.round((cachedTokens / activePeriod.input_tokens) * 100))
      : 0;

  const periodCost = activePeriod.cost_usd ?? 0;
  const allModelsFree =
    activePeriod.requests > 0 && byModel.length > 0 && byModel.every((m) => m.is_free);
  const freeOnlyLocked = Boolean(usage?.free_only_locked);
  const manualFreeOnly = Boolean(usage?.manual_free_only);
  const spendCapLocked = usage?.spend_cap_locked ?? (freeOnlyLocked && !manualFreeOnly);
  const spendCap = usage?.paid_spend_cap_usd ?? 10;
  const cycleSpend = usage?.cycle_spend_usd ?? usage?.lifetime_spend_usd ?? usage?.all_time?.cost_usd ?? 0;
  const cyclePct = spendCap > 0 ? Math.min(100, Math.round((cycleSpend / spendCap) * 100)) : 0;

  const priceSub =
    periodCost > 0
      ? 'OpenRouter billed USD'
      : spendCapLocked
        ? `Free-only ($${spendCap} cap hit)`
        : manualFreeOnly
          ? 'Free-only (manual pause)'
          : allModelsFree
            ? 'Free models ($0 billed)'
            : 'OpenRouter USD spend';

  const walletBalance = credits?.account_balance_usd;
  const syncTimestamp = usage?.synced_at || usage?.last_recorded_at || null;

  const kpis = [
    {
      label: 'INPUT TOKENS',
      value: formatCount(activePeriod.input_tokens),
      sub: 'Prompt · Resume · JD',
      color: '#60A5FA',
      bgTint: 'rgba(96, 165, 250, 0.06)',
      icon: <ArrowUpwardRoundedIcon sx={{ fontSize: 15, color: '#60A5FA' }} />,
      hint: 'Exact OpenRouter usage.prompt_tokens sent across evaluations',
    },
    {
      label: 'KV CACHED',
      value: formatCount(cachedTokens),
      sub: activePeriod.input_tokens > 0 ? `${cacheHitPct}% prefix hit rate` : 'Prompt prefix savings',
      color: '#2DD4BF',
      bgTint: 'rgba(45, 212, 191, 0.06)',
      icon: <BoltRoundedIcon sx={{ fontSize: 15, color: '#2DD4BF' }} />,
      hint: 'Exact OpenRouter prompt_tokens_details.cached_tokens — click to inspect per model',
      clickable: true,
    },
    {
      label: 'OUTPUT TOKENS',
      value: formatCount(activePeriod.output_tokens),
      sub: 'AI structured evaluation',
      color: '#22C55E',
      bgTint: 'rgba(34, 197, 94, 0.06)',
      icon: <ArrowDownwardRoundedIcon sx={{ fontSize: 15, color: '#22C55E' }} />,
      hint: 'Exact OpenRouter usage.completion_tokens returned by the model',
    },
    {
      label: 'TOTAL TOKENS',
      value: formatCount(activePeriod.total_tokens),
      sub: activeTabMeta.subtitle,
      color: ACCENT,
      bgTint: 'rgba(255, 77, 0, 0.06)',
      icon: <FunctionsRoundedIcon sx={{ fontSize: 15, color: ACCENT }} />,
      hint: 'Combined OpenRouter input + output tokens for this timeframe',
    },
    {
      label: 'PRICE',
      value: formatUsd(periodCost),
      sub: priceSub,
      color: '#FBBF24',
      bgTint: 'rgba(251, 191, 36, 0.06)',
      icon: <AttachMoneyRoundedIcon sx={{ fontSize: 15, color: '#FBBF24' }} />,
      hint: 'Exact OpenRouter usage.cost USD billed across evaluations in this timeframe',
    },
  ];

  const modelTooltip = hasDifferentLastEval
    ? `Active in Settings: ${configuredModel} · Last evaluation recorded: ${usage?.last_model}. Click to inspect per-model usage.`
    : `Active model configured in Settings: ${displayModel}. Click to inspect per-model usage.`;

  return (
    <>
      <BlockCard
        title="OpenRouter AI Token Usage"
        icon={<TokenIcon sx={{ fontSize: 18 }} />}
        expanded={expanded}
        onToggle={onToggle}
        badge={
          displayModel ? (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
              <Tooltip title={modelTooltip}>
                <Chip
                  label={displayModel}
                  size="small"
                  onClick={(e) => {
                    e.stopPropagation();
                    setDrawerOpen(true);
                  }}
                  sx={{
                    height: 21,
                    cursor: 'pointer',
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.62rem',
                    fontWeight: 700,
                    backgroundColor: 'rgba(255, 77, 0, 0.1)',
                    color: ACCENT,
                    border: '1px solid rgba(255, 77, 0, 0.28)',
                    '&:hover': { backgroundColor: 'rgba(255, 77, 0, 0.18)' },
                  }}
                />
              </Tooltip>
              {spendCapLocked ? (
                <Tooltip title={`$${spendCap.toFixed(2)} spend cap reached — locked to OpenRouter :free models (max 3 workers). Click to inspect or unlock a fresh $${spendCap.toFixed(2)} budget.`}>
                  <Chip
                    label={`FREE-ONLY ($${spendCap} CAP)`}
                    size="small"
                    onClick={(e) => {
                      e.stopPropagation();
                      setDrawerOpen(true);
                    }}
                    sx={{
                      height: 20,
                      cursor: 'pointer',
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.56rem',
                      fontWeight: 800,
                      backgroundColor: 'rgba(245, 158, 11, 0.14)',
                      color: '#FBBF24',
                      border: '1px solid rgba(245, 158, 11, 0.35)',
                    }}
                  />
                </Tooltip>
              ) : manualFreeOnly ? (
                <Tooltip title="Manual Free Models Only mode active — paid models paused (max 3 workers, jittered retry on 429)">
                  <Chip
                    label="FREE-ONLY (MANUAL)"
                    size="small"
                    onClick={(e) => {
                      e.stopPropagation();
                      setDrawerOpen(true);
                    }}
                    sx={{
                      height: 20,
                      cursor: 'pointer',
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.56rem',
                      fontWeight: 800,
                      backgroundColor: 'rgba(34, 197, 94, 0.14)',
                      color: '#22C55E',
                      border: '1px solid rgba(34, 197, 94, 0.35)',
                    }}
                  />
                </Tooltip>
              ) : usage?.hybrid_mode_enabled ? (
                <Tooltip title={`Hybrid Mode active: prioritizes :free models first and routes to your configured paid model if congested (locks to :free only at $${spendCap.toFixed(2)} spend)`}>
                  <Chip
                    label="HYBRID FREE→PAID"
                    size="small"
                    sx={{
                      height: 20,
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.56rem',
                      fontWeight: 800,
                      backgroundColor: 'rgba(34, 197, 94, 0.1)',
                      color: '#22C55E',
                      border: '1px solid rgba(34, 197, 94, 0.28)',
                    }}
                  />
                </Tooltip>
              ) : null}
            </Box>
          ) : undefined
        }
        action={
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.85, flexWrap: 'wrap' }}>
            <Tooltip title="Total AI job-resume evaluations completed in the selected period">
              <Box
                sx={{
                  px: 1.15,
                  py: 0.4,
                  borderRadius: 1,
                  backgroundColor: '#121215',
                  border: `1px solid ${BORDER}`,
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.65rem',
                  color: '#D4D4D8',
                }}
              >
                <strong style={{ color: '#FFFFFF' }}>{formatCount(activePeriod.requests)}</strong>{' '}
                evaluation{activePeriod.requests === 1 ? '' : 's'}
              </Box>
            </Tooltip>

            {walletBalance !== null && walletBalance !== undefined && (
              <Tooltip title="Live OpenRouter prepaid wallet credits (total_credits - total_usage) from GET /api/v1/credits">
                <Box
                  onClick={() => setDrawerOpen(true)}
                  sx={{
                    px: 1.15,
                    py: 0.4,
                    borderRadius: 1,
                    cursor: 'pointer',
                    backgroundColor: 'rgba(34, 197, 94, 0.08)',
                    border: '1px solid rgba(34, 197, 94, 0.28)',
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.65rem',
                    fontWeight: 700,
                    color: '#22C55E',
                    '&:hover': { backgroundColor: 'rgba(34, 197, 94, 0.14)' },
                  }}
                >
                  CREDITS: {formatUsd(walletBalance)}
                </Box>
              </Tooltip>
            )}

            <Button
              size="small"
              variant="outlined"
              endIcon={<OpenInNewRoundedIcon sx={{ fontSize: 12 }} />}
              onClick={() => setDrawerOpen(true)}
              sx={{
                height: 26,
                px: 1.15,
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.63rem',
                fontWeight: 700,
                color: '#2DD4BF',
                borderColor: 'rgba(45, 212, 191, 0.3)',
                backgroundColor: 'rgba(45, 212, 191, 0.06)',
                '&:hover': {
                  borderColor: '#2DD4BF',
                  backgroundColor: 'rgba(45, 212, 191, 0.14)',
                },
              }}
            >
              MODELS ({byModel.length || allTimeModelCount})
            </Button>

            <Tooltip title="Sync live OpenRouter usage and credits now">
              <span>
                <IconButton
                  size="small"
                  onClick={onRefresh}
                  disabled={loading}
                  sx={{ color: TEXT_SEC, '&:hover': { color: ACCENT } }}
                >
                  {loading ? (
                    <CircularProgress size={14} sx={{ color: ACCENT }} />
                  ) : (
                    <RefreshIcon sx={{ fontSize: 16 }} />
                  )}
                </IconButton>
              </span>
            </Tooltip>
          </Box>
        }
      >
        {/* Segmented Daily / Monthly / Yearly Bar + Live Telemetry Source */}
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 1.5,
            mb: 1.75,
          }}
        >
          <Box
            sx={{
              display: 'inline-flex',
              p: 0.4,
              borderRadius: 1.25,
              backgroundColor: '#0A0A0C',
              border: `1px solid ${BORDER}`,
              gap: 0.4,
            }}
          >
            {WINDOW_TABS.map((tab) => {
              const active = selectedWindow === tab.key;
              return (
                <Box
                  key={tab.key}
                  onClick={() => setSelectedWindow(tab.key)}
                  sx={{
                    px: 1.75,
                    py: 0.65,
                    borderRadius: 0.9,
                    cursor: 'pointer',
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.68rem',
                    fontWeight: 800,
                    letterSpacing: '0.07em',
                    backgroundColor: active ? ACCENT : 'transparent',
                    color: active ? '#FFFFFF' : TEXT_SEC,
                    boxShadow: active ? '0 0 14px rgba(255, 77, 0, 0.25)' : 'none',
                    transition: 'all 0.15s ease',
                    '&:hover': {
                      color: '#FFFFFF',
                      backgroundColor: active ? ACCENT : 'rgba(255, 255, 255, 0.04)',
                    },
                  }}
                >
                  {tab.label}
                </Box>
              );
            })}
          </Box>

          <Typography
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.62rem',
              color: '#71717A',
            }}
          >
            Direct OpenRouter API telemetry
          </Typography>
        </Box>

        {/* Inline Paid Cycle Guard & Free-Only Quick Controls */}
        {usage && (
          <Box
            sx={{
              mb: 2,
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
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: 1.5,
            }}
          >
            <Box sx={{ flex: '1 1 260px', minWidth: 220 }}>
              <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1, mb: 0.65 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                  <ShieldRoundedIcon
                    sx={{
                      fontSize: 15,
                      color: spendCapLocked ? '#FBBF24' : manualFreeOnly ? '#22C55E' : '#38BDF8',
                    }}
                  />
                  <Typography
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.64rem',
                      fontWeight: 800,
                      color: '#E4E4E7',
                      letterSpacing: '0.06em',
                    }}
                  >
                    CYCLE SPEND CAP: {formatUsd(cycleSpend)} / {formatUsd(spendCap)} ({cyclePct}%)
                  </Typography>
                </Box>
                <Typography
                  sx={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.58rem',
                    fontWeight: 700,
                    color: spendCapLocked ? '#FBBF24' : manualFreeOnly ? '#22C55E' : TEXT_SEC,
                  }}
                >
                  {spendCapLocked
                    ? 'LOCKED TO :FREE'
                    : manualFreeOnly
                      ? 'PAID PAUSED (:FREE + JITTER)'
                      : `${formatUsd(Math.max(0, spendCap - cycleSpend))} remaining`}
                </Typography>
              </Box>
              <Box
                sx={{
                  height: 5,
                  borderRadius: 999,
                  overflow: 'hidden',
                  backgroundColor: '#18181B',
                }}
              >
                <Box
                  sx={{
                    width: `${cyclePct}%`,
                    height: '100%',
                    backgroundColor: spendCapLocked ? '#F59E0B' : manualFreeOnly ? '#22C55E' : '#38BDF8',
                    transition: 'width 0.3s ease',
                  }}
                />
              </Box>
            </Box>

            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
              {onToggleFreeOnly && (
                <Button
                  size="small"
                  variant={manualFreeOnly ? 'contained' : 'outlined'}
                  disabled={togglingFreeOnly}
                  onClick={() => void onToggleFreeOnly(!manualFreeOnly)}
                  startIcon={
                    togglingFreeOnly ? (
                      <CircularProgress size={12} sx={{ color: manualFreeOnly ? '#050505' : '#22C55E' }} />
                    ) : manualFreeOnly ? (
                      <PlayCircleOutlineRoundedIcon sx={{ fontSize: 15 }} />
                    ) : (
                      <PauseCircleOutlineRoundedIcon sx={{ fontSize: 15 }} />
                    )
                  }
                  sx={{
                    height: 28,
                    px: 1.25,
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.62rem',
                    fontWeight: 800,
                    color: manualFreeOnly ? '#050505' : '#22C55E',
                    backgroundColor: manualFreeOnly ? '#22C55E' : 'rgba(34, 197, 94, 0.08)',
                    borderColor: 'rgba(34, 197, 94, 0.35)',
                    '&:hover': {
                      backgroundColor: manualFreeOnly ? '#4ADE80' : 'rgba(34, 197, 94, 0.16)',
                      borderColor: '#22C55E',
                    },
                  }}
                >
                  {manualFreeOnly ? 'RESUME PAID' : 'FREE MODELS ONLY'}
                </Button>
              )}

              {spendCapLocked && onUnlockBudget && (
                <Button
                  size="small"
                  variant="contained"
                  disabled={unlocking}
                  onClick={() => void onUnlockBudget()}
                  startIcon={
                    unlocking ? (
                      <CircularProgress size={12} sx={{ color: '#050505' }} />
                    ) : (
                      <LockOpenRoundedIcon sx={{ fontSize: 14 }} />
                    )
                  }
                  sx={{
                    height: 28,
                    px: 1.25,
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.62rem',
                    fontWeight: 800,
                    backgroundColor: '#F59E0B',
                    color: '#050505',
                    '&:hover': { backgroundColor: '#FBBF24' },
                  }}
                >
                  {unlocking ? 'UNLOCKING...' : `UNLOCK $${spendCap} BUDGET`}
                </Button>
              )}
            </Box>
          </Box>
        )}

        {/* Primary 5-Card KPI Row: Input, KV Cached, Output, Total, Price */}
        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', lg: 'repeat(5, 1fr)' },
            gap: 1.5,
            mb: 2,
          }}
        >
          {kpis.map((metric) => (
            <Tooltip key={metric.label} title={metric.hint} placement="top">
              <Box
                onClick={metric.clickable ? () => setDrawerOpen(true) : undefined}
                sx={{
                  p: 1.75,
                  borderRadius: 1.5,
                  cursor: metric.clickable ? 'pointer' : 'default',
                  background: `linear-gradient(180deg, ${metric.bgTint} 0%, #101012 45%)`,
                  border: `1px solid ${BORDER}`,
                  borderTop: `2px solid ${metric.color}`,
                  transition: 'border-color 0.15s ease, transform 0.15s ease',
                  '&:hover': {
                    borderColor: metric.clickable ? alpha(metric.color, 0.5) : 'rgba(255, 255, 255, 0.18)',
                    borderTopColor: metric.color,
                    transform: 'translateY(-1px)',
                  },
                }}
              >
                <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1 }}>
                  <Typography
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.62rem',
                      fontWeight: 800,
                      letterSpacing: '0.08em',
                      color: TEXT_SEC,
                    }}
                  >
                    {metric.label}
                  </Typography>
                  {metric.icon}
                </Box>
                <Typography
                  sx={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '1.35rem',
                    fontWeight: 800,
                    lineHeight: 1.15,
                    color: metric.color,
                    mb: 0.6,
                  }}
                >
                  {metric.value}
                </Typography>
                <Typography
                  sx={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.62rem',
                    color: '#6B7280',
                  }}
                >
                  {metric.sub}
                </Typography>
              </Box>
            </Tooltip>
          ))}
        </Box>

        {/* Compact Token Split + Live Sync Footer */}
        <Box
          sx={{
            pt: 1.5,
            borderTop: `1px solid ${BORDER}`,
            display: 'flex',
            flexDirection: 'column',
            gap: 1.1,
          }}
        >
          {totalTokens > 0 && (
            <Box
              sx={{
                height: 6,
                borderRadius: 999,
                overflow: 'hidden',
                display: 'flex',
                backgroundColor: '#18181B',
              }}
            >
              <Box sx={{ width: `${uncachedInputShare}%`, backgroundColor: '#60A5FA', transition: 'width 0.3s ease' }} />
              <Box sx={{ width: `${cachedTotalShare}%`, backgroundColor: '#2DD4BF', transition: 'width 0.3s ease' }} />
              <Box sx={{ width: `${outputShare}%`, backgroundColor: '#22C55E', transition: 'width 0.3s ease' }} />
            </Box>
          )}

          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 1 }}>
            {totalTokens > 0 ? (
              <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.66rem', color: TEXT_SEC }}>
                TOKEN MIX:{' '}
                <strong style={{ color: '#60A5FA' }}>{inputShare}% Input</strong>
                {' · '}
                <strong style={{ color: '#2DD4BF' }}>{cacheHitPct}% KV Cached</strong>
                {' · '}
                <strong style={{ color: '#22C55E' }}>{outputShare}% Output</strong>
              </Typography>
            ) : (
              <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.66rem', color: '#6B7280' }}>
                {usage?.has_api_key
                  ? `No OpenRouter evaluations logged for ${activeTabMeta.subtitle.toLowerCase()} yet.`
                  : 'Add your OpenRouter API key in Settings to track token usage and spend.'}
              </Typography>
            )}

            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
              {usage?.last_recorded_at && (
                <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.62rem', color: '#6B7280' }}>
                  LAST EVAL: {formatDateTime(usage.last_recorded_at)}
                </Typography>
              )}
              {syncTimestamp && (
                <Tooltip title="Real-time OpenRouter & local telemetry sync (auto-refreshes every 10s & on events)">
                  <Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.65 }}>
                    <Box
                      sx={{
                        width: 6,
                        height: 6,
                        borderRadius: '50%',
                        backgroundColor: '#22C55E',
                        boxShadow: '0 0 6px #22C55E',
                      }}
                    />
                    <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.64rem', color: '#A1A1AA' }}>
                      LAST SYNCED: {formatSyncTime(syncTimestamp)}
                    </Typography>
                  </Box>
                </Tooltip>
              )}
            </Box>
          </Box>
        </Box>
      </BlockCard>

      <ModelUsageDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        usage={usage}
        initialWindow={selectedWindow}
        onRefresh={onRefresh}
        onUnlockBudget={onUnlockBudget}
        loading={loading}
        unlocking={unlocking}
        onToggleFreeOnly={onToggleFreeOnly}
        togglingFreeOnly={togglingFreeOnly}
      />
    </>
  );
}
