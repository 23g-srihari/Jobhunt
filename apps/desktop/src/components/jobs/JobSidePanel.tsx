import React, { useState, useEffect, useRef } from 'react';
import {
  Drawer,
  Box,
  Typography,
  IconButton,
  alpha,
  TextField,
  InputAdornment,
  Chip,
  Menu,
  MenuItem,
} from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';
import CalendarTodayIcon from '@mui/icons-material/CalendarToday';
import SearchIcon from '@mui/icons-material/Search';
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import OpenInNewIcon from '@mui/icons-material/OpenInNew';
import KeyboardArrowDownIcon from '@mui/icons-material/KeyboardArrowDown';
import { Job, JobStatus } from '@/types/job';
import { JOB_STATUSES, getScoreColor, getStatusConfig } from '@/constants/jobs';

const ACCENT_COLOR = '#FF4D00';
const PIPELINE_STAGE_ORDER: JobStatus[] = [
  'TAILORED',
  'APPLIED',
  'SCREENING',
  'TECHNICAL',
  'ACCEPTED',
  'GHOSTED',
  'REJECTED',
];

interface JobSidePanelProps {
  jobs: Job[];
  initialJobId: string | null;
  open: boolean;
  onClose: () => void;
  onStatusUpdate?: (id: string, status: JobStatus) => void;
  onActiveJobChange?: (id: string) => void;
}

const formatDateTime = (dateStr?: string | null): string => {
  if (!dateStr) return '';
  const d = new Date(dateStr);
  if (isNaN(d.getTime())) return '';
  return d.toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  });
};

export const JobSidePanel: React.FC<JobSidePanelProps> = ({
  jobs,
  initialJobId,
  open,
  onClose,
  onStatusUpdate,
  onActiveJobChange,
}) => {
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [stageMenuAnchor, setStageMenuAnchor] = useState<null | HTMLElement>(null);
  const positionsScrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (open && initialJobId) {
      setActiveJobId(initialJobId);
      setSearchQuery('');
    }
  }, [open, initialJobId]);

  const filteredJobs = jobs.filter(
    (job) =>
      job.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
      job.location?.toLowerCase().includes(searchQuery.toLowerCase()) ||
      job.requiredSkills?.some((s) => s.toLowerCase().includes(searchQuery.toLowerCase()))
  );

  const activeJob = jobs.find((j) => j.id === activeJobId) || filteredJobs[0] || jobs[0];

  useEffect(() => {
    if (open && activeJob?.id) {
      onActiveJobChange?.(activeJob.id);
    }
  }, [open, activeJob?.id, onActiveJobChange]);

  if (!jobs || jobs.length === 0 || !activeJob) return null;

  const handleScroll = (direction: 'left' | 'right') => {
    if (positionsScrollRef.current) {
      const scrollAmount = 210;
      positionsScrollRef.current.scrollBy({
        left: direction === 'left' ? -scrollAmount : scrollAmount,
        behavior: 'smooth',
      });
    }
  };

  const activeJobDate = activeJob.appliedDate || activeJob.postedDate || activeJob.createdAt;
  const formattedActiveDateTime = formatDateTime(activeJobDate);
  const activeStatusCfg = getStatusConfig(activeJob.status);

  return (
    <Drawer
      anchor="right"
      open={open}
      onClose={onClose}
      sx={{ zIndex: 1400 }}
      slotProps={{
        backdrop: {
          sx: { backdropFilter: 'blur(8px)', backgroundColor: 'rgba(0,0,0,0.8)' },
        },
        paper: {
          sx: {
            width: { xs: '100%', sm: 600 },
            bgcolor: '#050505',
            borderLeft: '1px solid rgba(255, 255, 255, 0.05)',
            display: 'flex',
            flexDirection: 'column',
            boxShadow: '-20px 0 60px rgba(0,0,0,0.6)',
            zIndex: 1400,
          },
        },
      }}
    >
      <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
        {/* Header Section */}
        <Box sx={{ p: { xs: 2.5, sm: 4 }, pb: 2.5, borderBottom: '1px solid rgba(255, 255, 255, 0.05)', position: 'relative' }}>
          <IconButton
            onClick={onClose}
            sx={{
              position: 'absolute',
              right: 16,
              top: 16,
              color: 'rgba(255,255,255,0.3)',
              backgroundColor: 'rgba(255,255,255,0.03)',
              '&:hover': { color: '#fff', backgroundColor: 'rgba(255,255,255,0.08)' },
            }}
          >
            <CloseIcon />
          </IconButton>

          {/* Search Bar */}
          <Box sx={{ pr: 6, mb: 2 }}>
            <TextField
              size="small"
              fullWidth
              placeholder="Search positions, skills, location..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              InputProps={{
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchIcon sx={{ color: 'rgba(255,255,255,0.35)', fontSize: 16 }} />
                  </InputAdornment>
                ),
                endAdornment: searchQuery ? (
                  <InputAdornment position="end">
                    <IconButton size="small" onClick={() => setSearchQuery('')} sx={{ color: 'rgba(255,255,255,0.4)', p: 0.5 }}>
                      <CloseIcon sx={{ fontSize: 14 }} />
                    </IconButton>
                  </InputAdornment>
                ) : null,
              }}
              sx={{
                '& .MuiOutlinedInput-root': {
                  backgroundColor: 'rgba(255, 255, 255, 0.03)',
                  fontSize: '0.78rem',
                  borderRadius: 1.5,
                  height: 36,
                  color: '#fff',
                  '& fieldset': { borderColor: 'rgba(255,255,255,0.08)' },
                  '&:hover fieldset': { borderColor: 'rgba(255,255,255,0.2)' },
                  '&.Mui-focused fieldset': { borderColor: ACCENT_COLOR },
                },
              }}
            />
          </Box>

          {/* Company Name + Active Stage Pill */}
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 1.5, mb: 0.5 }}>
            <Typography sx={{ fontWeight: 900, fontSize: { xs: '1.5rem', sm: '2rem' }, color: '#fff', letterSpacing: '-0.02em', lineHeight: 1.1 }}>
              {activeJob.company.toUpperCase()}
            </Typography>
            <Chip
              size="small"
              label={activeStatusCfg.label.toUpperCase()}
              deleteIcon={onStatusUpdate ? <KeyboardArrowDownIcon sx={{ fontSize: 15, color: `${activeStatusCfg.color} !important` }} /> : undefined}
              onDelete={onStatusUpdate ? (e) => setStageMenuAnchor(e.currentTarget as HTMLElement) : undefined}
              onClick={onStatusUpdate ? (e) => setStageMenuAnchor(e.currentTarget) : undefined}
              sx={{
                fontFamily: "'JetBrains Mono', monospace",
                fontWeight: 800,
                fontSize: '0.68rem',
                letterSpacing: '0.06em',
                color: activeStatusCfg.color,
                backgroundColor: alpha(activeStatusCfg.color, 0.14),
                border: `1px solid ${alpha(activeStatusCfg.color, 0.45)}`,
                cursor: onStatusUpdate ? 'pointer' : 'default',
                '&:hover': onStatusUpdate
                  ? { backgroundColor: alpha(activeStatusCfg.color, 0.22) }
                  : undefined,
              }}
            />
          </Box>

          {onStatusUpdate && (
            <Menu
              anchorEl={stageMenuAnchor}
              open={Boolean(stageMenuAnchor)}
              onClose={() => setStageMenuAnchor(null)}
              sx={{ zIndex: 1500 }}
              slotProps={{
                paper: {
                  sx: {
                    bgcolor: '#111111',
                    border: '1px solid rgba(255,255,255,0.12)',
                    minWidth: 165,
                  },
                },
              }}
            >
              {PIPELINE_STAGE_ORDER.map((stage) => {
                const cfg = JOB_STATUSES[stage];
                const isCurrent = activeJob.status === stage;
                return (
                  <MenuItem
                    key={stage}
                    selected={isCurrent}
                    onClick={() => {
                      setStageMenuAnchor(null);
                      if (stage !== activeJob.status) {
                        onStatusUpdate(activeJob.id, stage);
                      }
                    }}
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.72rem',
                      fontWeight: isCurrent ? 800 : 600,
                      color: cfg.color,
                      py: 0.9,
                      '&.Mui-selected': { bgcolor: alpha(cfg.color, 0.14) },
                      '&:hover': { bgcolor: alpha(cfg.color, 0.1) },
                    }}
                  >
                    {cfg.label.toUpperCase()}
                  </MenuItem>
                );
              })}
            </Menu>
          )}

          {/* Date & Metadata Bar */}
          <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 1.5, mb: 2.5 }}>
            {formattedActiveDateTime && (
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.6 }}>
                <CalendarTodayIcon sx={{ fontSize: 12, color: ACCENT_COLOR }} />
                <Typography sx={{ fontSize: '0.72rem', color: 'rgba(255,255,255,0.75)', fontWeight: 600, fontFamily: "'JetBrains Mono', monospace" }}>
                  {formattedActiveDateTime}
                </Typography>
              </Box>
            )}
            {activeJob.location && (
              <Typography sx={{ fontSize: '0.72rem', color: 'rgba(255,255,255,0.45)', fontWeight: 500 }}>
                • {activeJob.location}
              </Typography>
            )}
          </Box>

          {/* Position Selector Carousel */}
          <Box sx={{ mb: 1 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1.2 }}>
              <Typography sx={{ color: 'rgba(255,255,255,0.4)', fontSize: '0.62rem', fontWeight: 800, letterSpacing: '0.1em' }}>
                SELECT_POSITION ({filteredJobs.length})
              </Typography>

              {filteredJobs.length > 1 && (
                <Box sx={{ display: 'flex', gap: 0.75 }}>
                  <IconButton
                    size="small"
                    onClick={() => handleScroll('left')}
                    sx={{
                      width: 24,
                      height: 24,
                      color: 'rgba(255,255,255,0.7)',
                      border: '1px solid rgba(255,255,255,0.1)',
                      bgcolor: 'rgba(255,255,255,0.03)',
                      borderRadius: 1,
                      '&:hover': { bgcolor: 'rgba(255,255,255,0.1)', color: '#fff' },
                    }}
                  >
                    <ChevronLeftIcon sx={{ fontSize: 16 }} />
                  </IconButton>
                  <IconButton
                    size="small"
                    onClick={() => handleScroll('right')}
                    sx={{
                      width: 24,
                      height: 24,
                      color: 'rgba(255,255,255,0.7)',
                      border: '1px solid rgba(255,255,255,0.1)',
                      bgcolor: 'rgba(255,255,255,0.03)',
                      borderRadius: 1,
                      '&:hover': { bgcolor: 'rgba(255,255,255,0.1)', color: '#fff' },
                    }}
                  >
                    <ChevronRightIcon sx={{ fontSize: 16 }} />
                  </IconButton>
                </Box>
              )}
            </Box>

            <Box
              ref={positionsScrollRef}
              sx={{
                display: 'flex',
                gap: 1.5,
                overflowX: 'auto',
                pb: 1,
                pt: 0.5,
                scrollBehavior: 'smooth',
                scrollbarWidth: 'none',
                '&::-webkit-scrollbar': { display: 'none' },
              }}
            >
              {filteredJobs.map((job) => {
                const isSelected = activeJob.id === job.id;
                const matchCol = getScoreColor(job.matchScore);
                const roleStageCfg = getStatusConfig(job.status);

                return (
                  <Box
                    key={job.id}
                    onClick={() => setActiveJobId(job.id)}
                    sx={{
                      p: 1.5,
                      bgcolor: isSelected ? alpha(ACCENT_COLOR, 0.12) : 'rgba(255,255,255,0.02)',
                      border: '1px solid',
                      borderColor: isSelected ? ACCENT_COLOR : 'rgba(255,255,255,0.08)',
                      borderRadius: 1.5,
                      cursor: 'pointer',
                      minWidth: 190,
                      maxWidth: 220,
                      flexShrink: 0,
                      position: 'relative',
                      transition: 'all 0.2s',
                      '&:hover': {
                        borderColor: isSelected ? ACCENT_COLOR : 'rgba(255,255,255,0.25)',
                        bgcolor: isSelected ? alpha(ACCENT_COLOR, 0.16) : 'rgba(255,255,255,0.05)',
                      },
                    }}
                  >
                    <Typography
                      sx={{
                        color: isSelected ? '#fff' : 'rgba(255,255,255,0.7)',
                        fontSize: '0.78rem',
                        fontWeight: 800,
                        whiteSpace: 'nowrap',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        mb: 0.5,
                      }}
                    >
                      {job.title}
                    </Typography>
                    <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
                      <Typography sx={{ fontSize: '0.65rem', color: matchCol, fontWeight: 700 }}>
                        {job.matchScore}% Match
                      </Typography>
                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                        <Typography
                          sx={{
                            fontSize: '0.55rem',
                            fontFamily: "'JetBrains Mono', monospace",
                            fontWeight: 800,
                            color: roleStageCfg.color,
                          }}
                        >
                          {roleStageCfg.label.toUpperCase()}
                        </Typography>
                        {job.sourceUrl && (
                          <OpenInNewIcon
                            onClick={(e) => {
                              e.stopPropagation();
                              window.open(job.sourceUrl, '_blank');
                            }}
                            sx={{ fontSize: 13, color: 'text.secondary', '&:hover': { color: '#FF4D00' } }}
                          />
                        )}
                      </Box>
                    </Box>
                  </Box>
                );
              })}
            </Box>
          </Box>
        </Box>

        {/* Body Content */}
        <Box sx={{ p: { xs: 2.5, sm: 4 }, flex: 1, overflowY: 'auto' }}>
          <Typography sx={{ fontWeight: 800, fontSize: '1.2rem', color: '#fff', mb: 1 }}>
            {activeJob.title}
          </Typography>
          <Typography sx={{ color: '#FF4D00', fontSize: '0.85rem', fontWeight: 600, mb: 3 }}>
            {activeJob.salary || 'Competitive Salary'} • {activeJob.location || 'Remote'}
          </Typography>

          <Typography sx={{ fontSize: '0.75rem', fontWeight: 800, color: 'text.secondary', letterSpacing: '0.08em', mb: 1 }}>
            JOB DESCRIPTION
          </Typography>
          <Typography
            sx={{
              color: 'rgba(255,255,255,0.75)',
              fontSize: '0.82rem',
              lineHeight: 1.8,
              whiteSpace: 'pre-wrap',
              fontFamily: "'JetBrains Mono', monospace",
            }}
          >
            {activeJob.jdRawText || activeJob.description || 'No job description text provided.'}
          </Typography>
        </Box>
      </Box>
    </Drawer>
  );
};
