import { useEffect, useMemo, useRef, useState } from 'react';
import {
  alpha,
  Box,
  Button,
  Chip,
  CircularProgress,
  IconButton,
  InputAdornment,
  Paper,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';
import SearchIcon from '@mui/icons-material/Search';
import CloseIcon from '@mui/icons-material/Close';
import PauseIcon from '@mui/icons-material/Pause';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import SwapVertIcon from '@mui/icons-material/SwapVert';
import ContentCopyIcon from '@mui/icons-material/ContentCopy';
import KeyboardArrowDownIcon from '@mui/icons-material/KeyboardArrowDown';
import KeyboardArrowRightIcon from '@mui/icons-material/KeyboardArrowRight';
import dayjs from 'dayjs';
import { HuntActivityItem } from '@/services/collectionService';

export type LogFilter =
  | 'ALL'
  | 'ERROR'
  | 'WARNING'
  | 'INFO'
  | 'ORCHESTRATOR'
  | 'SCHEDULER'
  | 'LINKEDIN'
  | 'INDEED'
  | 'NAUKRI'
  | 'ENRICHER'
  | 'AI_MATCHER'
  | 'STORAGE'
  | 'API';

export type ConsoleScope = 'DAY' | 'ALL';

interface ActivityTimelineProps {
  activities: HuntActivityItem[];
  loading: boolean;
  liveConnected: boolean;
  selectedDate: string | null;
  consoleScope: ConsoleScope;
  onConsoleScopeChange: (scope: ConsoleScope) => void;
  compareDateOptions?: string[];
  onSwitchConsoleDate?: (dateId: string) => void;
  filter: LogFilter;
  onFilterChange: (next: LogFilter) => void;
  isPaused: boolean;
  queuedCount: number;
  onTogglePause: () => void;
  freshIds: Set<string>;
  onCopyFeedback: (message: string) => void;
}

type SortOrder = 'NEWEST' | 'TAIL';

const SOURCE_COLOR: Record<string, string> = {
  ORCHESTRATOR: '#3B82F6',
  SCHEDULER: '#818CF8',
  COLLECTOR: '#C084FC',
  LINKEDIN: '#38BDF8',
  INDEED: '#A78BFA',
  NAUKRI: '#2DD4BF',
  ENRICHER: '#F59E0B',
  AI_MATCHER: '#22C55E',
  RESUME_MANAGER: '#E879F9',
  STORAGE: '#06B6D4',
  API: '#FB7185',
};

function getLevelVisual(level: string, source: string) {
  const lvl = level.toUpperCase();
  if (lvl === 'ERROR') {
    return { badge: 'ERR', color: '#EF4444', bg: 'rgba(239, 68, 68, 0.12)', stripe: '#EF4444' };
  }
  if (lvl === 'WARNING' || lvl === 'WARN') {
    return { badge: 'WRN', color: '#F59E0B', bg: 'rgba(245, 158, 11, 0.10)', stripe: '#F59E0B' };
  }
  const srcColor = SOURCE_COLOR[source.toUpperCase()] || '#22C55E';
  return { badge: 'INF', color: srcColor, bg: 'transparent', stripe: 'transparent' };
}

function formatLogTime(raw: string): string {
  const parsed = dayjs(raw);
  if (!parsed.isValid()) return raw;
  return parsed.format('HH:mm:ss.SSS');
}

export function formatCopyLine(item: HuntActivityItem): string {
  const ist = dayjs(item.timestamp).isValid()
    ? dayjs(item.timestamp).format('YYYY-MM-DD HH:mm:ss.SSS [IST]')
    : item.timestamp;
  return `[${ist}] [${item.level.toUpperCase()}] [${item.source.toUpperCase()}] ${item.message}`;
}

export function ActivityTimeline({
  activities,
  loading,
  liveConnected,
  selectedDate,
  consoleScope,
  onConsoleScopeChange,
  compareDateOptions = [],
  onSwitchConsoleDate,
  filter,
  onFilterChange,
  isPaused,
  queuedCount,
  onTogglePause,
  freshIds,
  onCopyFeedback,
}: ActivityTimelineProps) {
  const [searchText, setSearchText] = useState('');
  const [sortOrder, setSortOrder] = useState<SortOrder>('NEWEST');
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const scrollContainerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return;
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      if (tag === 'input' || tag === 'textarea' || target?.isContentEditable) return;
      e.preventDefault();
      searchInputRef.current?.focus();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const counts = useMemo(() => {
    const map: Record<LogFilter, number> = {
      ALL: activities.length,
      ERROR: 0,
      WARNING: 0,
      INFO: 0,
      ORCHESTRATOR: 0,
      SCHEDULER: 0,
      LINKEDIN: 0,
      INDEED: 0,
      NAUKRI: 0,
      ENRICHER: 0,
      AI_MATCHER: 0,
      STORAGE: 0,
      API: 0,
    };
    for (const item of activities) {
      const lvl = item.level.toUpperCase();
      if (lvl === 'ERROR') {
        map.ERROR += 1;
      } else if (lvl === 'WARNING' || lvl === 'WARN') {
        map.WARNING += 1;
      } else {
        map.INFO += 1;
      }

      const src = item.source.toUpperCase() as LogFilter;
      if (src in map && src !== 'ALL' && src !== 'ERROR' && src !== 'WARNING' && src !== 'INFO') {
        map[src] += 1;
      }
    }
    return map;
  }, [activities]);

  const filteredRows = useMemo(() => {
    const q = searchText.trim().toLowerCase();
    const matched = activities.filter((item) => {
      const lvl = item.level.toUpperCase();
      const src = item.source.toUpperCase();
      if (filter === 'ERROR') {
        if (lvl !== 'ERROR') return false;
      } else if (filter === 'WARNING') {
        if (lvl !== 'WARNING' && lvl !== 'WARN') return false;
      } else if (filter === 'INFO') {
        if (lvl === 'ERROR' || lvl === 'WARNING' || lvl === 'WARN') return false;
      } else if (filter !== 'ALL' && src !== filter) {
        return false;
      }
      if (!q) return true;
      return (
        item.message.toLowerCase().includes(q) ||
        src.toLowerCase().includes(q) ||
        lvl.toLowerCase().includes(q) ||
        item.timestamp.toLowerCase().includes(q)
      );
    });
    return sortOrder === 'TAIL' ? [...matched].reverse() : matched;
  }, [activities, filter, searchText, sortOrder]);

  useEffect(() => {
    if (sortOrder === 'TAIL' && !isPaused && scrollContainerRef.current) {
      scrollContainerRef.current.scrollTop = scrollContainerRef.current.scrollHeight;
    }
  }, [filteredRows.length, sortOrder, isPaused]);

  const handleCopySingleLine = async (item: HuntActivityItem) => {
    try {
      await navigator.clipboard.writeText(formatCopyLine(item));
      onCopyFeedback('Copied log line to clipboard.');
    } catch {
      onCopyFeedback('Clipboard copy failed.');
    }
  };

  const filterPills: Array<{ id: LogFilter; label: string; alwaysVisible?: boolean }> = [
    { id: 'ALL', label: `ALL (${counts.ALL})`, alwaysVisible: true },
    { id: 'ERROR', label: `ERROR (${counts.ERROR})`, alwaysVisible: true },
    { id: 'WARNING', label: `WARNING (${counts.WARNING})`, alwaysVisible: true },
    { id: 'INFO', label: `INFO (${counts.INFO})`, alwaysVisible: true },
    { id: 'ORCHESTRATOR', label: `ORCH (${counts.ORCHESTRATOR})` },
    { id: 'SCHEDULER', label: `SCHED (${counts.SCHEDULER})` },
    { id: 'LINKEDIN', label: `LINKEDIN (${counts.LINKEDIN})` },
    { id: 'INDEED', label: `INDEED (${counts.INDEED})` },
    { id: 'NAUKRI', label: `NAUKRI (${counts.NAUKRI})` },
    { id: 'ENRICHER', label: `ENRICHER (${counts.ENRICHER})` },
    { id: 'AI_MATCHER', label: `AI (${counts.AI_MATCHER})` },
    { id: 'STORAGE', label: `STORAGE (${counts.STORAGE})` },
    { id: 'API', label: `API (${counts.API})` },
  ];

  return (
    <Paper
      sx={{
        backgroundColor: '#040605',
        border: '1px solid',
        borderColor: liveConnected && !isPaused ? 'rgba(34, 197, 94, 0.25)' : 'rgba(255,255,255,0.09)',
        borderRadius: 1.5,
        overflow: 'hidden',
        boxShadow:
          liveConnected && !isPaused ? '0 0 28px rgba(34, 197, 94, 0.05)' : 'none',
      }}
    >
      {/* Top Terminal Control Bar */}
      <Box
        sx={{
          px: 2,
          py: 1.25,
          backgroundColor: '#080B09',
          borderBottom: '1px solid rgba(255,255,255,0.07)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: 1.25,
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
          {compareDateOptions.length === 2 && onSwitchConsoleDate ? (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, flexWrap: 'wrap' }}>
              {compareDateOptions.map((d, idx) => {
                const active = consoleScope === 'DAY' && selectedDate === d;
                const label = dayjs(d).isValid() ? dayjs(d).format('DD MMM') : d;
                return (
                  <Chip
                    key={d}
                    size="small"
                    label={`${idx === 0 ? 'A' : 'B'}: ${label}`}
                    onClick={() => {
                      onConsoleScopeChange('DAY');
                      onSwitchConsoleDate(d);
                    }}
                    sx={{
                      height: 20,
                      cursor: 'pointer',
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.6rem',
                      fontWeight: 800,
                      bgcolor: active ? alpha('#22C55E', 0.16) : alpha('#fff', 0.04),
                      color: active ? '#22C55E' : 'text.secondary',
                      border: `1px solid ${active ? alpha('#22C55E', 0.45) : 'rgba(255,255,255,0.08)'}`,
                    }}
                  />
                );
              })}
              <Chip
                size="small"
                label="ALL RECENT"
                onClick={() => onConsoleScopeChange('ALL')}
                sx={{
                  height: 20,
                  cursor: 'pointer',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.6rem',
                  fontWeight: 800,
                  bgcolor: consoleScope === 'ALL' ? alpha('#22C55E', 0.16) : alpha('#fff', 0.04),
                  color: consoleScope === 'ALL' ? '#22C55E' : 'text.secondary',
                  border: `1px solid ${consoleScope === 'ALL' ? alpha('#22C55E', 0.45) : 'rgba(255,255,255,0.08)'}`,
                }}
              />
            </Box>
          ) : selectedDate ? (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
              <Chip
                size="small"
                label={`${selectedDate} IST`}
                onClick={() => onConsoleScopeChange('DAY')}
                sx={{
                  height: 20,
                  cursor: 'pointer',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.6rem',
                  fontWeight: 800,
                  bgcolor: consoleScope === 'DAY' ? alpha('#22C55E', 0.16) : alpha('#fff', 0.04),
                  color: consoleScope === 'DAY' ? '#22C55E' : 'text.secondary',
                  border: `1px solid ${consoleScope === 'DAY' ? alpha('#22C55E', 0.45) : 'rgba(255,255,255,0.08)'}`,
                }}
              />
              <Tooltip title="Show all recent SQLite logs across all days, including standalone API, Resume & Storage events">
                <Chip
                  size="small"
                  label="ALL RECENT"
                  onClick={() => onConsoleScopeChange('ALL')}
                  sx={{
                    height: 20,
                    cursor: 'pointer',
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.6rem',
                    fontWeight: 800,
                    bgcolor: consoleScope === 'ALL' ? alpha('#22C55E', 0.16) : alpha('#fff', 0.04),
                    color: consoleScope === 'ALL' ? '#22C55E' : 'text.secondary',
                    border: `1px solid ${consoleScope === 'ALL' ? alpha('#22C55E', 0.45) : 'rgba(255,255,255,0.08)'}`,
                  }}
                />
              </Tooltip>
            </Box>
          ) : (
            <Typography
              variant="caption"
              sx={{
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.64rem',
                color: '#22C55E',
                fontWeight: 700,
              }}
            >
              ALL RECENT
            </Typography>
          )}

          <Typography
            variant="caption"
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.64rem',
              color: 'text.disabled',
            }}
          >
            {filteredRows.length}/{activities.length} lines
          </Typography>
        </Box>

        {/* Search & Stream Controls */}
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
          <TextField
            inputRef={searchInputRef}
            size="small"
            placeholder="Search logs... (press /)"
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            InputProps={{
              startAdornment: (
                <InputAdornment position="start">
                  <SearchIcon sx={{ fontSize: 15, color: '#22C55E' }} />
                </InputAdornment>
              ),
              endAdornment: searchText ? (
                <InputAdornment position="end">
                  <IconButton size="small" onClick={() => setSearchText('')}>
                    <CloseIcon sx={{ fontSize: 13 }} />
                  </IconButton>
                </InputAdornment>
              ) : null,
            }}
            sx={{
              width: { xs: 190, sm: 240 },
              '& .MuiOutlinedInput-root': {
                height: 28,
                fontSize: '0.7rem',
                fontFamily: "'JetBrains Mono', monospace",
                backgroundColor: '#050505',
                '& fieldset': { borderColor: 'rgba(255,255,255,0.12)' },
                '&:hover fieldset': { borderColor: 'rgba(34, 197, 94, 0.45)' },
                '&.Mui-focused fieldset': { borderColor: '#22C55E' },
              },
            }}
          />

          <Tooltip title={isPaused ? 'Resume live stream and flush queued logs' : 'Pause incoming live logs'}>
            <Button
              size="small"
              variant="outlined"
              startIcon={isPaused ? <PlayArrowIcon sx={{ fontSize: 14 }} /> : <PauseIcon sx={{ fontSize: 14 }} />}
              onClick={onTogglePause}
              sx={{
                height: 28,
                px: 1.25,
                fontSize: '0.64rem',
                fontFamily: "'JetBrains Mono', monospace",
                fontWeight: 800,
                color: isPaused ? '#F59E0B' : '#22C55E',
                borderColor: alpha(isPaused ? '#F59E0B' : '#22C55E', 0.4),
                bgcolor: isPaused ? alpha('#F59E0B', 0.08) : alpha('#22C55E', 0.06),
              }}
            >
              {isPaused ? `RESUME${queuedCount > 0 ? ` (+${queuedCount})` : ''}` : 'PAUSE'}
            </Button>
          </Tooltip>

          <Tooltip title="Toggle between Newest First and Tail (chronological auto-scroll)">
            <Button
              size="small"
              variant="outlined"
              startIcon={<SwapVertIcon sx={{ fontSize: 14 }} />}
              onClick={() => setSortOrder((prev) => (prev === 'NEWEST' ? 'TAIL' : 'NEWEST'))}
              sx={{
                height: 28,
                px: 1.25,
                fontSize: '0.64rem',
                fontFamily: "'JetBrains Mono', monospace",
                fontWeight: 700,
                color: sortOrder === 'TAIL' ? '#22C55E' : 'text.secondary',
                borderColor: sortOrder === 'TAIL' ? alpha('#22C55E', 0.4) : 'rgba(255,255,255,0.12)',
              }}
            >
              {sortOrder === 'NEWEST' ? 'NEWEST' : 'TAIL'}
            </Button>
          </Tooltip>
        </Box>
      </Box>

      {/* Filter Pills Bar */}
      <Box
        sx={{
          px: 2,
          py: 1,
          backgroundColor: '#060807',
          borderBottom: '1px solid rgba(255,255,255,0.06)',
          display: 'flex',
          alignItems: 'center',
          gap: 0.75,
          overflowX: 'auto',
          scrollbarWidth: 'none',
          '&::-webkit-scrollbar': { display: 'none' },
          '& > *': { flexShrink: 0 },
        }}
      >
        {filterPills.map((pill) => {
          const active = filter === pill.id;
          const isErrorPill = pill.id === 'ERROR';
          const isWarningPill = pill.id === 'WARNING';
          const chipAccent = isErrorPill ? '#EF4444' : isWarningPill ? '#F59E0B' : '#22C55E';
          const hasCount = counts[pill.id] > 0;
          const hiddenEmpty = !pill.alwaysVisible && !hasCount && !active;
          if (hiddenEmpty) return null;

          const inactiveText =
            isErrorPill && hasCount
              ? '#FCA5A5'
              : isWarningPill && hasCount
                ? '#FDE68A'
                : 'text.secondary';

          return (
            <Chip
              key={pill.id}
              size="small"
              label={pill.label}
              onClick={() => onFilterChange(pill.id)}
              sx={{
                height: 21,
                cursor: 'pointer',
                fontSize: '0.58rem',
                fontFamily: "'JetBrains Mono', monospace",
                fontWeight: active ? 800 : 600,
                borderRadius: 0.75,
                bgcolor: active ? alpha(chipAccent, 0.16) : alpha('#fff', 0.03),
                color: active ? chipAccent : inactiveText,
                border: '1px solid',
                borderColor: active
                  ? alpha(chipAccent, 0.45)
                  : (isErrorPill || isWarningPill) && hasCount
                    ? alpha(chipAccent, 0.25)
                    : 'rgba(255,255,255,0.08)',
              }}
            />
          );
        })}
      </Box>

      {/* Terminal Rows Body with Sleek Dark Matrix Scrollbar */}
      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', py: 10 }}>
          <CircularProgress size={24} sx={{ color: '#22C55E' }} />
        </Box>
      ) : filteredRows.length === 0 ? (
        <Box sx={{ py: 8, px: 3, textAlign: 'center' }}>
          <Typography
            variant="caption"
            sx={{ fontFamily: "'JetBrains Mono', monospace", color: 'text.disabled', fontSize: '0.74rem' }}
          >
            {activities.length === 0
              ? consoleScope === 'ALL'
                ? '> No logs recorded yet in SQLite.'
                : '> No logs recorded yet for this day. Start a sweep from Dashboard or switch to ALL RECENT.'
              : `> No log lines matching filter "${filter}"${searchText ? ` and "${searchText}"` : ''}.`}
          </Typography>
        </Box>
      ) : (
        <Box
          ref={scrollContainerRef}
          sx={{
            maxHeight: 540,
            overflowY: 'auto',
            fontFamily: "'JetBrains Mono', monospace",
            scrollbarWidth: 'thin',
            scrollbarColor: '#1E2A22 transparent',
            '&::-webkit-scrollbar': {
              width: 5,
            },
            '&::-webkit-scrollbar-track': {
              background: '#030403',
            },
            '&::-webkit-scrollbar-thumb': {
              backgroundColor: '#1E2A22',
              borderRadius: 999,
            },
            '&::-webkit-scrollbar-thumb:hover': {
              backgroundColor: 'rgba(34, 197, 94, 0.45)',
            },
          }}
        >
          {filteredRows.map((item) => {
            const visual = getLevelVisual(item.level, item.source);
            const isExpanded = expandedId === item.id;
            const isFresh = freshIds.has(item.id);
            const srcColor = SOURCE_COLOR[item.source.toUpperCase()] || '#9CA3AF';
            const upperLevel = item.level.toUpperCase();

            return (
              <Box
                key={item.id}
                sx={{
                  borderBottom: '1px solid rgba(255,255,255,0.035)',
                  borderLeft: `3px solid ${isFresh ? '#22C55E' : visual.stripe}`,
                  backgroundColor: isFresh
                    ? 'rgba(34, 197, 94, 0.10)'
                    : isExpanded
                      ? 'rgba(255,255,255,0.04)'
                      : visual.bg,
                  transition: 'background-color 0.6s ease',
                  '&:hover': {
                    backgroundColor: 'rgba(255,255,255,0.045)',
                  },
                  '&:hover .row-copy-btn': {
                    opacity: 1,
                  },
                }}
              >
                <Box
                  onClick={() => setExpandedId((prev) => (prev === item.id ? null : item.id))}
                  sx={{
                    px: 1.5,
                    py: 0.7,
                    cursor: 'pointer',
                    display: 'grid',
                    gridTemplateColumns: {
                      xs: '16px 82px 40px 84px 1fr 28px',
                      sm: '18px 98px 44px 108px 1fr 28px',
                    },
                    alignItems: 'center',
                    gap: 1,
                  }}
                >
                  {isExpanded ? (
                    <KeyboardArrowDownIcon sx={{ fontSize: 14, color: 'text.secondary' }} />
                  ) : (
                    <KeyboardArrowRightIcon sx={{ fontSize: 14, color: 'text.disabled' }} />
                  )}

                  <Typography
                    component="span"
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.67rem',
                      color: 'text.disabled',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {formatLogTime(item.timestamp)}
                  </Typography>

                  <Typography
                    component="span"
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.63rem',
                      fontWeight: 800,
                      color: visual.color,
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {visual.badge}
                  </Typography>

                  <Typography
                    component="span"
                    noWrap
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.66rem',
                      fontWeight: 700,
                      color: srcColor,
                    }}
                  >
                    {item.source.toUpperCase()}
                  </Typography>

                  <Typography
                    component="span"
                    noWrap={!isExpanded}
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.73rem',
                      color:
                        upperLevel === 'ERROR'
                          ? '#FCA5A5'
                          : upperLevel === 'WARNING' || upperLevel === 'WARN'
                            ? '#FDE68A'
                            : '#D4D4D8',
                    }}
                  >
                    {item.message}
                  </Typography>

                  <Tooltip title="Copy this log line">
                    <IconButton
                      className="row-copy-btn"
                      size="small"
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleCopySingleLine(item);
                      }}
                      sx={{
                        width: 24,
                        height: 24,
                        opacity: { xs: 0.75, md: 0.35 },
                        color: 'text.secondary',
                        transition: 'opacity 0.15s, color 0.15s',
                        '&:hover': {
                          opacity: 1,
                          color: '#22C55E',
                          bgcolor: alpha('#22C55E', 0.12),
                        },
                      }}
                    >
                      <ContentCopyIcon sx={{ fontSize: 13 }} />
                    </IconButton>
                  </Tooltip>
                </Box>

                {isExpanded && (
                  <Box
                    sx={{
                      px: 3,
                      pb: 1.5,
                      pt: 0.65,
                      backgroundColor: '#020302',
                      borderTop: '1px dashed rgba(255,255,255,0.07)',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 0.75,
                    }}
                  >
                    <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 1 }}>
                      <Typography
                        variant="caption"
                        sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.63rem', color: 'text.secondary' }}
                      >
                        IST: {dayjs(item.timestamp).isValid() ? dayjs(item.timestamp).format('DD MMM YYYY HH:mm:ss.SSS') : item.timestamp} · RAW: {item.timestamp} · LEVEL: {upperLevel} · SOURCE: {item.source.toUpperCase()}
                      </Typography>
                      <Button
                        size="small"
                        startIcon={<ContentCopyIcon sx={{ fontSize: 12 }} />}
                        onClick={() => void handleCopySingleLine(item)}
                        sx={{
                          height: 22,
                          fontSize: '0.6rem',
                          fontFamily: "'JetBrains Mono', monospace",
                          color: '#22C55E',
                        }}
                      >
                        Copy Line
                      </Button>
                    </Box>
                    <Typography
                      sx={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: '0.74rem',
                        color: '#E4E4E7',
                        whiteSpace: 'pre-wrap',
                        wordBreak: 'break-word',
                      }}
                    >
                      {item.message}
                    </Typography>
                  </Box>
                )}
              </Box>
            );
          })}
        </Box>
      )}
    </Paper>
  );
}
