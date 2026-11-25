import React, { useState, useEffect, useRef } from 'react';
import {
  Drawer,
  Box,
  Typography,
  IconButton,
  alpha,
  TextField,
  InputAdornment,
} from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';
import CalendarTodayIcon from '@mui/icons-material/CalendarToday';
import SearchIcon from '@mui/icons-material/Search';
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import OpenInNewIcon from '@mui/icons-material/OpenInNew';
import { Job, JobStatus } from '@/types/job';
import { getTierColor, getScoreColor } from '@/constants/jobs';

interface JobSidePanelProps {
  jobs: Job[];
  initialJobId: string | null;
  open: boolean;
  onClose: () => void;
  onStatusUpdate?: (id: string, status: JobStatus) => void;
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
}) => {
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const positionsScrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (open && initialJobId) {
      setActiveJobId(initialJobId);
    }
  }, [open, initialJobId]);

  if (!jobs || jobs.length === 0) return null;

  const filteredJobs = jobs.filter(
    (job) =>
      job.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
      job.location?.toLowerCase().includes(searchQuery.toLowerCase()) ||
      job.requiredSkills?.some((s) => s.toLowerCase().includes(searchQuery.toLowerCase()))
  );

  const activeJob = jobs.find((j) => j.id === activeJobId) || filteredJobs[0] || jobs[0];

  const handleScroll = (direction: 'left' | 'right') => {
    if (positionsScrollRef.current) {
      const scrollAmount = 210;
      positionsScrollRef.current.scrollBy({
        left: direction === 'left' ? -scrollAmount : scrollAmount,
        behavior: 'smooth',
      });
    }
  };

  const tierColor = getTierColor(activeJob.tier);
  const activeJobDate = activeJob.appliedDate || activeJob.postedDate || activeJob.createdAt;
  const formattedActiveDateTime = formatDateTime(activeJobDate);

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
                  '&.Mui-focused fieldset': { borderColor: tierColor },
                },
              }}
            />
          </Box>

          {/* Company Name */}
          <Typography sx={{ fontWeight: 900, fontSize: { xs: '1.5rem', sm: '2rem' }, color: '#fff', mb: 0.5, letterSpacing: '-0.02em', lineHeight: 1.1 }}>
            {activeJob.company.toUpperCase()}
          </Typography>

          {/* Date & Metadata Bar */}
          <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 1.5, mb: 2.5 }}>
            {formattedActiveDateTime && (
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.6 }}>
                <CalendarTodayIcon sx={{ fontSize: 12, color: tierColor }} />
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
                const isSelected = activeJobId === job.id;
                const matchCol = getScoreColor(job.matchScore);

                return (
                  <Box
                    key={job.id}
                    onClick={() => setActiveJobId(job.id)}
                    sx={{
                      p: 1.5,
                      bgcolor: isSelected ? alpha(tierColor, 0.12) : 'rgba(255,255,255,0.02)',
                      border: '1px solid',
                      borderColor: isSelected ? tierColor : 'rgba(255,255,255,0.08)',
                      borderRadius: 1.5,
                      cursor: 'pointer',
                      minWidth: 190,
                      maxWidth: 220,
                      flexShrink: 0,
                      position: 'relative',
                      transition: 'all 0.2s',
                      '&:hover': {
                        borderColor: isSelected ? tierColor : 'rgba(255,255,255,0.25)',
                        bgcolor: isSelected ? alpha(tierColor, 0.16) : 'rgba(255,255,255,0.05)',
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
                    <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                      <Typography sx={{ fontSize: '0.65rem', color: matchCol, fontWeight: 700 }}>
                        {job.matchScore}% Match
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
