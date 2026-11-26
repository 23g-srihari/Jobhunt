import { useEffect, useState, useMemo, useCallback } from 'react';
import {
  Box,
  Typography,
  alpha,
  Chip,
  Button,
  Snackbar,
  Alert,
} from '@mui/material';
import WorkIcon from '@mui/icons-material/Work';
import AppLayout from '@/components/layout/AppLayout';
import { Job, JobStatus } from '@/types/job';
import { getStatusConfig } from '@/constants/jobs';
import { matchingService, mapSummaryToJob } from '@/services';
import {
  JobCardList,
  JobCardGrid,
  JobFilters,
  JobStats,
  PipelineStatusMenu,
  SkeletonLoader,
} from '@/components/jobs';

export default function JobsPage() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Filter & View State
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [minMatchScore, setMinMatchScore] = useState(0);
  const [dateFilter, setDateFilter] = useState<{ startDate: string | null; endDate: string | null }>({
    startDate: null,
    endDate: null,
  });
  const [sortBy] = useState('matchScore');
  const [viewMode, setViewMode] = useState<'list' | 'grid'>('list');
  const [anchorEl, setAnchorEl] = useState<null | HTMLElement>(null);
  const [selectedJob, setSelectedJob] = useState<Job | null>(null);
  const [toast, setToast] = useState<{ open: boolean; message: string; severity: 'success' | 'error' }>({
    open: false,
    message: '',
    severity: 'success',
  });

  const loadJobs = useCallback(async (showToast = false) => {
    setLoading(true);
    setLoadError(null);
    try {
      const response = await matchingService.getApprovedJobs({ limit: 200, min_score: 0 });
      setJobs(response.jobs.map(mapSummaryToJob));
      if (showToast) {
        setToast({ open: true, message: 'Jobs refreshed from database', severity: 'success' });
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to load approved jobs';
      setLoadError(msg);
      if (showToast) {
        setToast({ open: true, message: msg, severity: 'error' });
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadJobs(false);
  }, [loadJobs]);

  // Keyboard Shortcuts ('/' to focus search, 'Escape' to blur/clear)
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === '/' && document.activeElement?.tagName !== 'INPUT' && document.activeElement?.tagName !== 'TEXTAREA') {
        e.preventDefault();
        const container = document.querySelector('[data-search-input]');
        if (container) {
          const inputEl = container.querySelector('input') as HTMLInputElement | null;
          inputEl?.focus();
        }
      }
      if (e.key === 'Escape' && document.activeElement?.tagName === 'INPUT') {
        const input = document.activeElement as HTMLInputElement;
        input.blur();
        setSearchQuery('');
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  const handleRefresh = useCallback(() => {
    void loadJobs(true);
  }, [loadJobs]);

  // Filter & Sort Logic
  const filteredJobs = useMemo(() => {
    return jobs
      .filter((job) => {
        const q = searchQuery.toLowerCase();
        const matchesSearch =
          !q ||
          job.title.toLowerCase().includes(q) ||
          job.company.toLowerCase().includes(q) ||
          (job.location?.toLowerCase().includes(q) ?? false);
        const matchesStatus = statusFilter === 'all' || job.status === statusFilter;
        const matchesMatchScore = job.matchScore >= minMatchScore;

        const targetDateStr = job.appliedDate || job.postedDate;
        const matchesDate =
          (!dateFilter.startDate && !dateFilter.endDate) ||
          (Boolean(targetDateStr) &&
            (() => {
              const jobDate = new Date(targetDateStr as string);
              const start = dateFilter.startDate ? new Date(dateFilter.startDate) : null;
              const end = dateFilter.endDate ? new Date(dateFilter.endDate) : null;
              if (start && end) return jobDate >= start && jobDate <= end;
              if (start) return jobDate >= start;
              if (end) return jobDate <= end;
              return true;
            })());

        return matchesSearch && matchesStatus && matchesDate && matchesMatchScore;
      })
      .sort((a, b) => {
        if (sortBy === 'matchScore') return b.matchScore - a.matchScore;
        if (sortBy === 'company') return a.company.localeCompare(b.company);
        if (sortBy === 'date') {
          return new Date(b.appliedDate || b.postedDate || 0).getTime() - new Date(a.appliedDate || a.postedDate || 0).getTime();
        }
        return 0;
      });
  }, [jobs, searchQuery, statusFilter, dateFilter, sortBy, minMatchScore]);

  // Stats Logic
  const stats = useMemo(
    () => ({
      TAILORED: jobs.filter((j) => j.status === 'TAILORED').length,
      APPLIED: jobs.filter((j) => j.status === 'APPLIED').length,
      SCREENING: jobs.filter((j) => j.status === 'SCREENING').length,
      TECHNICAL: jobs.filter((j) => j.status === 'TECHNICAL').length,
      ACCEPTED: jobs.filter((j) => j.status === 'ACCEPTED').length,
      GHOSTED: jobs.filter((j) => j.status === 'GHOSTED').length,
      REJECTED: jobs.filter((j) => j.status === 'REJECTED').length,
    }),
    [jobs]
  );

  const totalAppliedCount = useMemo(
    () => jobs.filter((j) => j.status !== 'TAILORED').length,
    [jobs]
  );

  // Handlers
  const handleMenuOpen = useCallback((event: React.MouseEvent<HTMLElement>, job: Job) => {
    event.stopPropagation();
    setAnchorEl(event.currentTarget);
    setSelectedJob(job);
  }, []);

  const handleMenuClose = useCallback(() => {
    setAnchorEl(null);
    setSelectedJob(null);
  }, []);

  const handleStatusChange = async (status: JobStatus) => {
    const target = selectedJob;
    handleMenuClose();
    if (!target) return;

    try {
      const updated = await matchingService.updateJobStage(target.id, status);
      setJobs((prev) =>
        prev.map((j) =>
          j.id === target.id
            ? {
                ...j,
                status: updated.pipeline_stage,
                appliedDate: updated.applied_at || undefined,
              }
            : j
        )
      );
      setToast({
        open: true,
        message: `Stage updated to ${getStatusConfig(updated.pipeline_stage).label}`,
        severity: 'success',
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to update job stage';
      setToast({ open: true, message: msg, severity: 'error' });
    }
  };

  const handleClearFilters = () => {
    setSearchQuery('');
    setStatusFilter('all');
    setMinMatchScore(0);
    setDateFilter({ startDate: null, endDate: null });
  };

  const activeStatusConfig = statusFilter !== 'all' ? getStatusConfig(statusFilter) : null;

  return (
    <AppLayout onRefresh={handleRefresh} isLoading={loading}>
      <Box sx={{ width: '100%', maxWidth: '100%', overflowX: 'hidden', boxSizing: 'border-box' }}>
        {/* Header & Quick Stats */}
        <JobStats
          totalJobs={jobs.length}
          appliedCount={totalAppliedCount}
          filteredCount={filteredJobs.length}
          viewMode={viewMode}
          onViewModeChange={setViewMode}
          statusFilter={statusFilter}
          onStatusFilterChange={setStatusFilter}
          stats={stats}
        />

        {/* Filters */}
        <JobFilters
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          dateFilter={dateFilter}
          onDateChange={(start, end) => setDateFilter({ startDate: start, endDate: end })}
          minMatchScore={minMatchScore}
          onMatchScoreChange={setMinMatchScore}
        />

        {/* Active Filter Summary */}
        {(statusFilter !== 'all' || searchQuery || dateFilter.startDate || dateFilter.endDate || minMatchScore > 0) && (
          <Box sx={{ display: 'flex', gap: 1, mb: 2, flexWrap: 'wrap', alignItems: 'center' }}>
            <Typography variant="caption" sx={{ fontSize: '0.72rem', color: 'text.secondary', mr: 0.5 }}>
              Active filters:
            </Typography>
            {minMatchScore > 0 && (
              <Chip
                label={`Match > ${minMatchScore}%`}
                size="small"
                onDelete={() => setMinMatchScore(0)}
                sx={{
                  height: 24,
                  fontSize: '0.7rem',
                  backgroundColor: alpha('#10B981', 0.15),
                  color: '#10B981',
                  '& .MuiChip-deleteIcon': { color: '#10B981', fontSize: 14, '&:hover': { color: '#34D399' } },
                }}
              />
            )}
            {searchQuery && (
              <Chip
                label={`Search: "${searchQuery}"`}
                size="small"
                onDelete={() => setSearchQuery('')}
                sx={{
                  height: 24,
                  fontSize: '0.7rem',
                  backgroundColor: alpha('#3B82F6', 0.15),
                  color: '#3B82F6',
                  '& .MuiChip-deleteIcon': { color: '#3B82F6', fontSize: 14, '&:hover': { color: '#60A5FA' } },
                }}
              />
            )}
            {activeStatusConfig && (
              <Chip
                label={`Status: ${activeStatusConfig.label}`}
                size="small"
                onDelete={() => setStatusFilter('all')}
                sx={{
                  height: 24,
                  fontSize: '0.7rem',
                  backgroundColor: alpha(activeStatusConfig.color, 0.15),
                  color: activeStatusConfig.color,
                  '& .MuiChip-deleteIcon': { color: activeStatusConfig.color, fontSize: 14, '&:hover': { color: '#fff' } },
                }}
              />
            )}
            {(dateFilter.startDate || dateFilter.endDate) && (
              <Chip
                label={`Date: ${dateFilter.startDate || '?'} to ${dateFilter.endDate || '?'}`}
                size="small"
                onDelete={() => setDateFilter({ startDate: null, endDate: null })}
                sx={{
                  height: 24,
                  fontSize: '0.7rem',
                  backgroundColor: alpha('#8B5CF6', 0.15),
                  color: '#8B5CF6',
                  '& .MuiChip-deleteIcon': { color: '#8B5CF6', fontSize: 14, '&:hover': { color: '#A78BFA' } },
                }}
              />
            )}
            <Button
              size="small"
              onClick={handleClearFilters}
              sx={{
                height: 24,
                fontSize: '0.7rem',
                color: 'text.secondary',
                '&:hover': { color: '#FFFFFF' },
              }}
            >
              Clear all
            </Button>
          </Box>
        )}

        {/* Content Area */}
        {loading ? (
          <SkeletonLoader />
        ) : loadError ? (
          <Alert
            severity="error"
            action={
              <Button color="inherit" size="small" onClick={() => void loadJobs(false)}>
                Retry
              </Button>
            }
            sx={{ mb: 2 }}
          >
            {loadError}
          </Alert>
        ) : filteredJobs.length === 0 ? (
          <Box
            sx={{
              p: 6,
              textAlign: 'center',
              backgroundColor: '#0A0A0A',
              borderRadius: 3,
              border: '1px dashed',
              borderColor: '#262626',
            }}
          >
            <WorkIcon sx={{ fontSize: 48, color: 'text.secondary', opacity: 0.5, mb: 2 }} />
            <Typography variant="h6" sx={{ mb: 1, color: '#fff' }}>
              {jobs.length === 0 ? 'No AI-approved jobs yet' : 'No matching jobs found'}
            </Typography>
            <Typography variant="body2" color="text.secondary">
              {jobs.length === 0
                ? 'Run a collection and AI matching sweep from Settings to populate tailored opportunities.'
                : 'Try adjusting your filters'}
            </Typography>
          </Box>
        ) : (
          <Box
            sx={
              viewMode === 'list'
                ? {
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 1,
                  }
                : {
                    display: 'grid',
                    gridTemplateColumns: {
                      xs: '1fr',
                      sm: 'repeat(2, 1fr)',
                      md: 'repeat(2, 1fr)',
                      lg: 'repeat(3, 1fr)',
                      xl: 'repeat(4, 1fr)',
                    },
                    gap: { xs: 1.5, sm: 2 },
                  }
            }
          >
            {filteredJobs.map((job) =>
              viewMode === 'list' ? (
                <JobCardList key={job.id} job={job} onMenuOpen={handleMenuOpen} />
              ) : (
                <JobCardGrid key={job.id} job={job} onMenuOpen={handleMenuOpen} />
              )
            )}
          </Box>
        )}

        {/* Quick Actions Menu */}
        <PipelineStatusMenu
          anchorEl={anchorEl}
          onClose={handleMenuClose}
          selectedJob={selectedJob}
          onStatusChange={handleStatusChange}
        />

        {/* Local Notification Toast */}
        <Snackbar
          open={toast.open}
          autoHideDuration={3000}
          onClose={() => setToast((prev) => ({ ...prev, open: false }))}
          anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        >
          <Alert
            onClose={() => setToast((prev) => ({ ...prev, open: false }))}
            severity={toast.severity}
            variant="filled"
            sx={{ width: '100%' }}
          >
            {toast.message}
          </Alert>
        </Snackbar>
      </Box>
    </AppLayout>
  );
}
