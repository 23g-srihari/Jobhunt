import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Alert, Box, Snackbar, useMediaQuery, useTheme } from '@mui/material';
import AppLayout from '@/components/layout/AppLayout';
import { JobSidePanel } from '@/components/jobs';
import {
  KanbanBoard,
  KanbanColumn,
  KanbanCompanyGroup,
  PipelineTelemetryGrid,
  TelemetryBar,
} from '@/components/dashboard';
import { JOB_STATUSES } from '@/constants/jobs';
import { mapDetailToJob, matchingService } from '@/services';
import { Activity, Job, JobStatus } from '@/types/job';

const KANBAN_STATUS_ORDER: JobStatus[] = [
  'SCREENING',
  'TECHNICAL',
  'ACCEPTED',
  'REJECTED',
];

function getCompanyGroupKey(job: Job): string {
  const raw = (job.company || '').trim();
  if (!raw || raw.toLowerCase() === 'unknown company') {
    return `unknown::${job.id}`;
  }
  return raw.toLowerCase();
}

function groupJobsByCompany(stageJobs: Job[]): KanbanCompanyGroup[] {
  const byCompany = new Map<string, { displayCompany: string; jobs: Job[] }>();

  for (const job of stageJobs) {
    const displayCompany = (job.company || '').trim() || 'Unknown Company';
    const key = getCompanyGroupKey(job);
    const existing = byCompany.get(key);
    if (existing) {
      existing.jobs.push(job);
    } else {
      byCompany.set(key, { displayCompany, jobs: [job] });
    }
  }

  return Array.from(byCompany.entries())
    .map(([groupKey, { displayCompany, jobs }]) => {
      const sorted = [...jobs].sort((a, b) => b.matchScore - a.matchScore);
      return {
        groupKey,
        company: displayCompany,
        jobs: sorted,
        primaryJob: sorted[0],
        topScore: sorted[0].matchScore,
      };
    })
    .sort((a, b) => b.topScore - a.topScore);
}

export default function DashboardPage() {
  const theme = useTheme();
  const isMobile = useMediaQuery(theme.breakpoints.down('lg'));

  const [jobs, setJobs] = useState<Job[]>([]);
  const [rawJobsFound, setRawJobsFound] = useState<number>(0);
  const [matchThreshold, setMatchThreshold] = useState<number>(70);
  const [jobDetailsById, setJobDetailsById] = useState<Record<string, Job>>({});
  const fetchingDetailIdsRef = useRef<Set<string>>(new Set());

  const [activities, setActivities] = useState<Activity[]>([]);
  const [isHunting, setIsHunting] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [lastSync, setLastSync] = useState(() => new Date().toISOString());

  const [drawerJobIds, setDrawerJobIds] = useState<string[]>([]);
  const [initialJobId, setInitialJobId] = useState<string | null>(null);
  const [sidePanelOpen, setSidePanelOpen] = useState(false);
  const [selectedColumn, setSelectedColumn] = useState<string | null>('SCREENING');
  const [toast, setToast] = useState<{
    open: boolean;
    message: string;
    severity: 'success' | 'info' | 'error';
  }>({
    open: false,
    message: '',
    severity: 'info',
  });

  const appendActivity = useCallback((description: string, color = '#FF4D00') => {
    setActivities((prev) => [
      ...prev.slice(-24),
      {
        id: `act-${Date.now()}`,
        type: 'INFO',
        title: 'Dashboard Event',
        date: new Date().toISOString(),
        description,
        color,
      },
    ]);
  }, []);

  const loadDashboardData = useCallback(async (showToast = false) => {
    setRefreshing(true);
    try {
      const [settingsRes, telemetryRes, allJobs] = await Promise.all([
        matchingService.getSettings().catch(() => null),
        matchingService.getTelemetry().catch(() => null),
        matchingService.getAllApprovedJobs(0),
      ]);

      if (settingsRes && typeof settingsRes.match_threshold === 'number') {
        setMatchThreshold(settingsRes.match_threshold);
      }
      if (telemetryRes) {
        setRawJobsFound(telemetryRes.raw_jobs_found);
      } else {
        setRawJobsFound(allJobs.length);
      }

      setJobs(allJobs);
      setLastSync(new Date().toISOString());

      if (showToast) {
        setToast({ open: true, message: 'Pipeline synced with backend.', severity: 'success' });
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to load dashboard pipeline';
      if (showToast) {
        setToast({ open: true, message: msg, severity: 'error' });
      }
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboardData(false);
  }, [loadDashboardData]);

  useEffect(() => {
    const handleFocusOrVisibility = () => {
      if (document.visibilityState === 'visible') {
        void loadDashboardData(false);
      }
    };
    window.addEventListener('focus', handleFocusOrVisibility);
    document.addEventListener('visibilitychange', handleFocusOrVisibility);
    return () => {
      window.removeEventListener('focus', handleFocusOrVisibility);
      document.removeEventListener('visibilitychange', handleFocusOrVisibility);
    };
  }, [loadDashboardData]);

  const handleToggleHunt = () => {
    setIsHunting((prev) => {
      const next = !prev;
      appendActivity(
        next
          ? '[AGENT] Autonomous collection sweep engaged.'
          : '[AGENT] Collection sweep aborted by operator.'
      );
      setToast({
        open: true,
        message: next ? 'Autonomous Agent engaged.' : 'Agent hunt aborted.',
        severity: next ? 'success' : 'info',
      });
      return next;
    });
  };

  const handleSyncTelemetry = () => {
    void loadDashboardData(true);
    appendActivity('[SYNC] Pipeline state refreshed from database.');
  };

  const handleRefresh = () => {
    void loadDashboardData(true);
  };

  const handleMoveCompanyStage = async (
    groupKey: string,
    company: string,
    sourceStatus: JobStatus,
    targetStatus: JobStatus
  ) => {
    const jobsToMove = jobs.filter(
      (job) => getCompanyGroupKey(job) === groupKey && job.status === sourceStatus
    );
    if (jobsToMove.length === 0) return;

    const snapshot = jobs;
    const movingIds = new Set(jobsToMove.map((j) => j.id));

    setJobs((prev) =>
      prev.map((job) =>
        movingIds.has(job.id)
          ? {
              ...job,
              status: targetStatus,
            }
          : job
      )
    );

    try {
      const updates = await Promise.all(
        jobsToMove.map((job) => matchingService.updateJobStage(job.id, targetStatus))
      );
      const updatesById = new Map(updates.map((u) => [u.job_id, u]));

      setJobs((prev) =>
        prev.map((job) => {
          const updated = updatesById.get(job.id);
          if (!updated) return job;
          return {
            ...job,
            status: updated.pipeline_stage,
            appliedDate: updated.applied_at || undefined,
          };
        })
      );

      const label = JOB_STATUSES[targetStatus]?.label || targetStatus;
      appendActivity(
        `[PIPELINE] Moved ${company} (${jobsToMove.length} role${jobsToMove.length === 1 ? '' : 's'}) -> ${label.toUpperCase()}.`
      );
      setToast({ open: true, message: `${company} moved to ${label}`, severity: 'success' });
    } catch (err) {
      setJobs(snapshot);
      const msg = err instanceof Error ? err.message : 'Failed to update company stage';
      setToast({ open: true, message: msg, severity: 'error' });
    }
  };

  const handleSingleJobStageUpdate = useCallback(
    async (jobId: string, targetStatus: JobStatus) => {
      const snapshot = jobs;
      setJobs((prev) =>
        prev.map((job) => (job.id === jobId ? { ...job, status: targetStatus } : job))
      );

      try {
        const updated = await matchingService.updateJobStage(jobId, targetStatus);
        setJobs((prev) =>
          prev.map((job) =>
            job.id === jobId
              ? {
                  ...job,
                  status: updated.pipeline_stage,
                  appliedDate: updated.applied_at || undefined,
                }
              : job
          )
        );
        const label = JOB_STATUSES[updated.pipeline_stage]?.label || updated.pipeline_stage;
        setToast({ open: true, message: `Role moved to ${label}`, severity: 'success' });
      } catch (err) {
        setJobs(snapshot);
        const msg = err instanceof Error ? err.message : 'Failed to update role stage';
        setToast({ open: true, message: msg, severity: 'error' });
      }
    },
    [jobs]
  );

  const handleHydrateJobDetail = useCallback(
    async (jobId: string) => {
      if (jobDetailsById[jobId] || fetchingDetailIdsRef.current.has(jobId)) {
        return;
      }
      fetchingDetailIdsRef.current.add(jobId);
      try {
        const detail = await matchingService.getApprovedJobDetail(jobId);
        const mapped = mapDetailToJob(detail);
        setJobDetailsById((prev) => ({ ...prev, [jobId]: mapped }));
      } catch {
        // Keep summary fields if detail fetch fails
      } finally {
        fetchingDetailIdsRef.current.delete(jobId);
      }
    },
    [jobDetailsById]
  );

  const handleCompanyClick = (group: KanbanCompanyGroup) => {
    setDrawerJobIds(group.jobs.map((j) => j.id));
    setInitialJobId(group.primaryJob.id);
    setSidePanelOpen(true);
    void handleHydrateJobDetail(group.primaryJob.id);
  };

  const selectedCompanyJobs = useMemo(() => {
    const idSet = new Set(drawerJobIds);
    return jobs
      .filter((job) => idSet.has(job.id))
      .map((job) => {
        const detail = jobDetailsById[job.id];
        if (!detail) return job;
        return {
          ...detail,
          status: job.status,
          appliedDate: job.appliedDate ?? detail.appliedDate,
        };
      });
  }, [jobs, drawerJobIds, jobDetailsById]);

  const columns: KanbanColumn[] = useMemo(
    () =>
      KANBAN_STATUS_ORDER.map((id) => ({
        id,
        label: JOB_STATUSES[id].label,
        color: JOB_STATUSES[id].color,
        groups: groupJobsByCompany(jobs.filter((j) => j.status === id)),
      })),
    [jobs]
  );

  return (
    <AppLayout onRefresh={handleRefresh} isLoading={refreshing}>
      <Box
        sx={{
          width: '100%',
          minWidth: 0,
          overflowX: 'hidden',
          display: 'flex',
          flexDirection: 'column',
          gap: 3,
          pb: 6,
        }}
      >
        {/* TOP TELEMETRY BAR */}
        <TelemetryBar
          isHunting={isHunting}
          onToggleHunt={handleToggleHunt}
          activities={activities}
          emailSyncInfo={{ enabled: true, lastSync }}
          onSyncEmails={handleSyncTelemetry}
        />

        {/* FULL-WIDTH PIPELINE VITALS (5 CARDS) */}
        <PipelineTelemetryGrid
          jobs={jobs}
          rawJobsFound={rawJobsFound}
          matchThreshold={matchThreshold}
        />

        {/* FULL-WIDTH 4-COLUMN COMPANY PIPELINE KANBAN */}
        <Box sx={{ width: '100%', minWidth: 0 }}>
          <KanbanBoard
            isMobile={isMobile}
            columns={columns}
            selectedColumn={selectedColumn}
            onSelectedColumnChange={setSelectedColumn}
            onMoveCompanyStage={handleMoveCompanyStage}
            onCompanyClick={handleCompanyClick}
          />
        </Box>

        {/* COMPANY DEEP-DIVE DRAWER */}
        <JobSidePanel
          jobs={selectedCompanyJobs}
          initialJobId={initialJobId}
          open={sidePanelOpen}
          onClose={() => setSidePanelOpen(false)}
          onStatusUpdate={handleSingleJobStageUpdate}
          onActiveJobChange={handleHydrateJobDetail}
        />

        {/* NOTIFICATION TOAST */}
        <Snackbar
          open={toast.open}
          autoHideDuration={2500}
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
