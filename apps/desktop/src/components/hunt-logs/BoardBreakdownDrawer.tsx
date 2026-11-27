import {
  alpha,
  Box,
  Button,
  Chip,
  Drawer,
  IconButton,
  Paper,
  Tooltip,
  Typography,
} from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';
import OpenInNewIcon from '@mui/icons-material/OpenInNew';
import FilterListIcon from '@mui/icons-material/FilterList';
import dayjs from 'dayjs';
import { useNavigate } from 'react-router-dom';
import { HuntActivityItem, HuntSession } from '@/services/collectionService';
import type { LogFilter } from './ActivityTimeline';
import {
  DEFAULT_PLATFORMS,
  deriveBoardHealth,
  getHealthVisuals,
} from './StrategyBreakdown';

interface BoardBreakdownDrawerProps {
  open: boolean;
  onClose: () => void;
  session: HuntSession | null;
  dayActivities: HuntActivityItem[];
  boardSource: string | null;
  slotLabel?: string;
  onSelectBoard: (source: string) => void;
  onFilterBoardLogs: (source: LogFilter, dateId: string) => void;
}

function toBoardLogFilter(source: string): LogFilter {
  const upper = source.toUpperCase();
  if (upper === 'LINKEDIN' || upper === 'INDEED' || upper === 'NAUKRI') {
    return upper;
  }
  return 'ALL';
}

export function BoardBreakdownDrawer({
  open,
  onClose,
  session,
  dayActivities,
  boardSource,
  slotLabel,
  onSelectBoard,
  onFilterBoardLogs,
}: BoardBreakdownDrawerProps) {
  const navigate = useNavigate();

  if (!session) return null;

  const platforms =
    session.platforms && session.platforms.length > 0 ? session.platforms : DEFAULT_PLATFORMS;
  const inspectedBoard =
    platforms.find((p) => p.source === boardSource) || platforms[0];
  const inspectedHealth = deriveBoardHealth(inspectedBoard, dayActivities);
  const visuals = getHealthVisuals(inspectedHealth.state);
  const formattedDate = dayjs(session.id).isValid()
    ? dayjs(session.id).format('DD MMM YYYY')
    : session.id;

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
            width: { xs: '100%', sm: 540 },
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
          px: 2.5,
          py: 2,
          borderBottom: '1px solid rgba(255,255,255,0.08)',
          backgroundColor: '#090909',
          flexShrink: 0,
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.85, flexWrap: 'wrap' }}>
            {slotLabel && (
              <Chip
                size="small"
                label={slotLabel}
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
            {visuals.icon}
            <Typography
              sx={{
                fontFamily: "'JetBrains Mono', monospace",
                fontWeight: 800,
                fontSize: '0.92rem',
                color: '#FFFFFF',
              }}
            >
              {inspectedBoard.name} Breakdown
            </Typography>
            <Chip
              size="small"
              label={visuals.label}
              sx={{
                height: 18,
                fontSize: '0.56rem',
                fontFamily: "'JetBrains Mono', monospace",
                fontWeight: 800,
                bgcolor: alpha(visuals.color, 0.14),
                color: visuals.color,
                borderRadius: 0.75,
              }}
            />
          </Box>
          <IconButton onClick={onClose} size="small" sx={{ color: 'text.secondary' }}>
            <CloseIcon fontSize="small" />
          </IconButton>
        </Box>

        <Box
          sx={{
            mt: 0.75,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 1,
          }}
        >
          <Typography
            variant="caption"
            sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.64rem', color: 'text.secondary' }}
          >
            {formattedDate} · {inspectedBoard.yield} scanned ·{' '}
            <Box component="span" sx={{ color: '#22C55E', fontWeight: 700 }}>
              {inspectedBoard.qualified} matched
            </Box>
          </Typography>
          <Button
            size="small"
            variant="outlined"
            startIcon={<FilterListIcon sx={{ fontSize: 13 }} />}
            onClick={() => onFilterBoardLogs(toBoardLogFilter(inspectedBoard.source), session.id)}
            sx={{
              height: 24,
              px: 1,
              fontSize: '0.58rem',
              fontFamily: "'JetBrains Mono', monospace",
              fontWeight: 700,
              color: '#22C55E',
              borderColor: alpha('#22C55E', 0.35),
              '&:hover': { bgcolor: alpha('#22C55E', 0.08), borderColor: '#22C55E' },
            }}
          >
            Filter Console Logs
          </Button>
        </Box>

        {/* Quick Board Switcher Tabs */}
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, mt: 1.5 }}>
          {platforms.map((board) => {
            const active = board.source === inspectedBoard.source;
            const h = deriveBoardHealth(board, dayActivities);
            const bv = getHealthVisuals(h.state);
            return (
              <Chip
                key={board.source}
                size="small"
                label={`${board.name} (${board.yield})`}
                onClick={() => onSelectBoard(board.source)}
                sx={{
                  height: 22,
                  cursor: 'pointer',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.6rem',
                  fontWeight: active ? 800 : 600,
                  borderRadius: 0.75,
                  bgcolor: active ? alpha(bv.color, 0.16) : alpha('#fff', 0.03),
                  color: active ? bv.color : 'text.secondary',
                  border: `1px solid ${active ? alpha(bv.color, 0.5) : 'rgba(255,255,255,0.08)'}`,
                }}
              />
            );
          })}
        </Box>
      </Box>

      {/* Scrollable Body */}
      <Box
        sx={{
          p: 2.5,
          overflowY: 'auto',
          flex: 1,
          display: 'flex',
          flexDirection: 'column',
          gap: 2,
          scrollbarWidth: 'thin',
          scrollbarColor: '#27272A transparent',
        }}
      >
        <Typography
          variant="caption"
          sx={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: '0.64rem',
            color: 'text.secondary',
          }}
        >
          Query target: {inspectedBoard.directive}
        </Typography>

        {inspectedHealth.message &&
          (inspectedHealth.state === 'FAILED' || inspectedHealth.state === 'THROTTLED') && (
            <Box
              sx={{
                px: 1.5,
                py: 1,
                borderRadius: 1,
                bgcolor: alpha(visuals.color, 0.08),
                border: `1px solid ${alpha(visuals.color, 0.25)}`,
              }}
            >
              <Typography
                variant="caption"
                sx={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.66rem',
                  color: inspectedHealth.state === 'FAILED' ? '#FCA5A5' : '#FDE68A',
                }}
              >
                {inspectedHealth.message}
              </Typography>
            </Box>
          )}

        {inspectedBoard.top_hits.length === 0 && inspectedBoard.rejections.length === 0 ? (
          <Paper
            sx={{
              p: 2.5,
              textAlign: 'center',
              backgroundColor: '#090909',
              border: '1px dashed rgba(255,255,255,0.08)',
              borderRadius: 1.25,
            }}
          >
            <Typography
              variant="caption"
              sx={{ color: 'text.disabled', fontFamily: "'JetBrains Mono', monospace", fontSize: '0.68rem' }}
            >
              No approved matches or failed/rejected jobs recorded on {inspectedBoard.name} for{' '}
              {formattedDate}.
            </Typography>
          </Paper>
        ) : (
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2.25 }}>
            {inspectedBoard.top_hits.length > 0 && (
              <Box>
                <Typography
                  variant="caption"
                  sx={{
                    color: '#22C55E',
                    fontWeight: 800,
                    fontFamily: "'JetBrains Mono', monospace",
                    display: 'block',
                    mb: 1,
                  }}
                >
                  TOP APPROVED MATCHES ({inspectedBoard.top_hits.length})
                </Typography>
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.9 }}>
                  {inspectedBoard.top_hits.map((hit) => (
                    <Box
                      key={hit.job_id}
                      sx={{
                        p: 1.25,
                        borderRadius: 1,
                        bgcolor: 'rgba(255,255,255,0.02)',
                        border: '1px solid rgba(255,255,255,0.07)',
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        gap: 1,
                      }}
                    >
                      <Box sx={{ minWidth: 0 }}>
                        <Typography variant="body2" noWrap sx={{ fontWeight: 700, fontSize: '0.78rem' }}>
                          {hit.title}
                        </Typography>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 0.25 }}>
                          <Typography variant="caption" color="text.secondary">
                            {hit.company}
                          </Typography>
                          <Chip
                            size="small"
                            label={`${hit.match_score}%`}
                            sx={{
                              height: 16,
                              fontSize: '0.56rem',
                              fontFamily: "'JetBrains Mono', monospace",
                              fontWeight: 800,
                              bgcolor: alpha('#22C55E', 0.14),
                              color: '#22C55E',
                            }}
                          />
                        </Box>
                      </Box>

                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, flexShrink: 0 }}>
                        {hit.url && (
                          <Tooltip title="Open Original Posting">
                            <IconButton
                              size="small"
                              component="a"
                              href={hit.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              sx={{ color: 'text.secondary', '&:hover': { color: '#fff' } }}
                            >
                              <OpenInNewIcon sx={{ fontSize: 15 }} />
                            </IconButton>
                          </Tooltip>
                        )}
                        <Button
                          size="small"
                          variant="outlined"
                          onClick={() => {
                            onClose();
                            navigate(`/job-description?id=${hit.job_id}`);
                          }}
                          sx={{
                            height: 24,
                            px: 1,
                            fontSize: '0.6rem',
                            fontFamily: "'JetBrains Mono', monospace",
                            fontWeight: 800,
                            color: 'primary.main',
                            borderColor: 'rgba(255, 77, 0, 0.4)',
                          }}
                        >
                          View
                        </Button>
                      </Box>
                    </Box>
                  ))}
                </Box>
              </Box>
            )}

            {inspectedBoard.rejections.length > 0 && (
              <Box>
                <Typography
                  variant="caption"
                  sx={{
                    color: '#F59E0B',
                    fontWeight: 800,
                    fontFamily: "'JetBrains Mono', monospace",
                    display: 'block',
                    mb: 1,
                  }}
                >
                  FAILED & REJECTED ({inspectedBoard.rejections.length})
                </Typography>
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.9 }}>
                  {inspectedBoard.rejections.map((rej) => {
                    const isFailed = rej.status === 'FAILED';
                    const chipColor = isFailed ? '#F59E0B' : '#EF4444';
                    return (
                      <Box
                        key={rej.job_id}
                        sx={{
                          p: 1.25,
                          borderRadius: 1,
                          bgcolor: 'rgba(255,255,255,0.02)',
                          border: '1px solid rgba(255,255,255,0.06)',
                        }}
                      >
                        <Box
                          sx={{
                            display: 'flex',
                            alignItems: 'flex-start',
                            justifyContent: 'space-between',
                            gap: 1,
                            mb: 0.5,
                          }}
                        >
                          <Box sx={{ minWidth: 0 }}>
                            <Typography variant="caption" sx={{ fontWeight: 800, display: 'block', color: '#E4E4E7' }}>
                              {rej.company}
                            </Typography>
                            {rej.title && (
                              <Typography variant="caption" sx={{ color: 'text.disabled', fontSize: '0.64rem', display: 'block' }}>
                                {rej.title}
                              </Typography>
                            )}
                          </Box>
                          <Chip
                            label={rej.status || 'DISCARDED'}
                            size="small"
                            sx={{
                              height: 17,
                              fontSize: '0.54rem',
                              fontFamily: "'JetBrains Mono', monospace",
                              fontWeight: 800,
                              bgcolor: alpha(chipColor, 0.14),
                              color: chipColor,
                              flexShrink: 0,
                            }}
                          />
                        </Box>
                        <Typography
                          variant="caption"
                          sx={{
                            color: 'text.secondary',
                            fontSize: '0.68rem',
                            lineHeight: 1.45,
                            display: 'block',
                          }}
                        >
                          {rej.reason}
                        </Typography>
                      </Box>
                    );
                  })}
                </Box>
              </Box>
            )}
          </Box>
        )}
      </Box>
    </Drawer>
  );
}
