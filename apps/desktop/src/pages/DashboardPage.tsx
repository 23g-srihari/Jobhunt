import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Box, useMediaQuery, useTheme } from '@mui/material';
import AppLayout from '@/components/layout/AppLayout';
import NotificationSnackbar from '@/components/common/NotificationSnackbar';
import { JobSidePanel } from '@/components/jobs';
import {
  CrawlGuideBanner,
  KanbanBoard,
  KanbanColumn,
  KanbanCompanyGroup,
  PipelineTelemetryGrid,
  TelemetryBar,
} from '@/components/dashboard';
import { JOB_STATUSES } from '@/constants/jobs';
import {
  collectionService,
  LogEventItem,
  mapDetailToJob,
  matchingService,
  SchedulerControlResponse,
  StartReadinessResponse,
} from '@/services';
import { Activity, Job, JobStatus } from '@/types/job';

const KANBAN_STATUS_ORDER: JobStatus[] = [
  'SCREENING',
  'TECHNICAL',
  'ACCEPTED',
  'REJECTED',
];

const MAX_TICKER_ACTIVITIES = 25;

function mapLogToActivity(item: LogEventItem, suffix = ''): Activity {
  const lvl = (item.level || 'INFO').toUpperCase();
  const src = (item.source || 'SYSTEM').toUpperCase();
  let color = '#FF4D00';
  if (lvl === 'ERROR') color = '#EF4444';
  else if (lvl === 'WARNING' || lvl === 'WARN') color = '#F59E0B';
  else if (src === 'ORCHESTRATOR' || src === 'AI_MATCHER' || src === 'SCHEDULER') color = '#22C55E';

  return {
    id: `${item.timestamp}::${src}::${item.message}${suffix}`,
    type: lvl,
    title: src,
    date: item.timestamp,
    description: `[${src}] ${item.message}`,
    color,
  };
}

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
  const [readiness, setReadiness] = useState<StartReadinessResponse | null>(null);
  const [schedulerStatus, setSchedulerStatus] = useState<SchedulerControlResponse | null>(null);
  const [isHunting, setIsHunting] = useState(false);
  const [isStopping, setIsStopping] = useState(false);
  const [togglingHunt, setTogglingHunt] = useState(false);
  const [schedulerHint, setSchedulerHint] = useState<string | null>(null);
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

  const sseRefreshTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const prevWasRunningRef = useRef(false);
  const prevActiveModeRef = useRef<string>('NONE');

  const prependActivity = useCallback((activity: Activity) => {
    setActivities((prev) => {
      const deduped = prev.filter((item) => item.id !== activity.id);
      return [activity, ...deduped].slice(0, MAX_TICKER_ACTIVITIES);
    });
  }, []);

  const appendLocalActivity = useCallback(
    (description: string, color = '#FF4D00') => {
      prependActivity({
        id: `local-${Date.now()}-${description}`,
        type: 'INFO',
        title: 'DASHBOARD',
        date: new Date().toISOString(),
        description,
        color,
      });
    },
    [prependActivity]
  );

  const loadDashboardData = useCallback(async (showToast = false) => {
    setRefreshing(true);
    try {
      const [settingsRes, telemetryRes, allJobs, schedulerRes, readinessRes, recentLogs] =
        await Promise.all([
          matchingService.getSettings().catch(() => null),
          matchingService.getTelemetry().catch(() => null),
          matchingService.getAllApprovedJobs(0),
          collectionService.getSchedulerStatus().catch(() => null),
          collectionService.getSystemReadiness().catch(() => null),
          collectionService.getRecentLogs(MAX_TICKER_ACTIVITIES).catch(() => null),
        ]);

      if (settingsRes && typeof settingsRes.match_threshold === 'number') {
        setMatchThreshold(settingsRes.match_threshold);
      }
      if (telemetryRes) {
        setRawJobsFound(telemetryRes.raw_jobs_found);
      } else {
        setRawJobsFound(allJobs.length);
      }
      if (readinessRes) {
        setReadiness(readinessRes);
        setIsHunting(readinessRes.scheduler_active);
      }
      if (schedulerRes) {
        setSchedulerStatus(schedulerRes);
        setIsHunting(schedulerRes.active);
        setSchedulerHint(schedulerRes.message || null);
      }
      if (recentLogs && recentLogs.length > 0) {
        setActivities((prev) => {
          const incoming = recentLogs.map((log) => mapLogToActivity(log));
          const seen = new Set(incoming.map((a) => a.id));
          const extraLocal = prev.filter((a) => !seen.has(a.id));
          return [...incoming, ...extraLocal].slice(0, MAX_TICKER_ACTIVITIES);
        });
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

  useEffect(() => {
    const streamUrl = collectionService.getLogStreamUrl();
    const eventSource = new EventSource(streamUrl);

    eventSource.onmessage = (event) => {
      try {
        const parsed = JSON.parse(event.data) as LogEventItem;
        if (!parsed || !parsed.message) return;
        prependActivity(mapLogToActivity(parsed));

        const src = (parsed.source || '').toUpperCase();
        const msg = parsed.message.toLowerCase();

        if (
          (src === 'SCHEDULER' || src === 'ORCHESTRATOR') &&
          (msg.startsWith('scheduler stopped:') ||
            msg.startsWith('halted mid-') ||
            msg.startsWith('bootstrap pipeline failed:') ||
            msg.startsWith('bootstrap stopped:'))
        ) {
          setIsHunting(false);
          setIsStopping(false);
          setSchedulerHint(parsed.message);
          setToast({ open: true, message: parsed.message, severity: 'error' });
        }

        const shouldRefreshPipeline =
          (src === 'ORCHESTRATOR' &&
            (msg.includes('finished') ||
              msg.includes('saved') ||
              msg.includes('completed') ||
              msg.includes('halted') ||
              msg.includes('phase'))) ||
          (src === 'SCHEDULER' && msg.includes('finished')) ||
          (src === 'AI_MATCHER' &&
            (msg.includes('approved') || msg.includes('completed') || msg.includes('finished'))) ||
          (src === 'ENRICHER' && msg.includes('enriched'));

        if (shouldRefreshPipeline) {
          if (sseRefreshTimerRef.current) {
            clearTimeout(sseRefreshTimerRef.current);
          }
          sseRefreshTimerRef.current = setTimeout(() => {
            void loadDashboardData(false);
          }, 900);
        }
      } catch {
        // Ignore malformed or keep-alive frames
      }
    };

    return () => {
      if (sseRefreshTimerRef.current) {
        clearTimeout(sseRefreshTimerRef.current);
      }
      eventSource.close();
    };
  }, [loadDashboardData, prependActivity]);

  const isPipelineRunning = Boolean(readiness?.is_running || schedulerStatus?.is_running);
  const activePhase = readiness?.active_phase || schedulerStatus?.active_phase || 'IDLE';
  const activeMode = readiness?.active_mode || schedulerStatus?.active_mode || 'NONE';

  // Detect transition from running -> idle so stats/Kanban/Banner update automatically
  useEffect(() => {
    const wasRunning = prevWasRunningRef.current;
    const wasMode = prevActiveModeRef.current;
    if (wasRunning && !isPipelineRunning) {
      setIsStopping(false);
      void loadDashboardData(false);
      if (wasMode === 'BOOTSTRAP' && readiness?.is_bootstrap_complete) {
        setToast({
          open: true,
          message: 'Bootstrap crawl complete! Click Start Incremental Crawl when ready.',
          severity: 'success',
        });
      }
    }
    prevWasRunningRef.current = isPipelineRunning;
    if (isPipelineRunning) {
      prevActiveModeRef.current = activeMode;
    } else if (!isPipelineRunning) {
      prevActiveModeRef.current = 'NONE';
    }
  }, [isPipelineRunning, activeMode, readiness?.is_bootstrap_complete, loadDashboardData]);

  // Live poll while pipeline is running/stopping (2.5s) or scheduler waiting (10s)
  useEffect(() => {
    if (!isHunting && !isPipelineRunning && !isStopping) return undefined;
    const intervalMs = isPipelineRunning || isStopping ? 2500 : 10000;
    const pollId = setInterval(() => {
      void Promise.all([
        collectionService.getSchedulerStatus(),
        collectionService.getSystemReadiness(),
      ])
        .then(([status, ready]) => {
          setSchedulerStatus(status);
          setReadiness(ready);
          setIsHunting(status.active);
          setSchedulerHint(status.message || null);
          if (!status.is_running && !ready.is_running) {
            setIsStopping(false);
          }
        })
        .catch(() => {
          // Keep current state across transient polling errors
        });
    }, intervalMs);
    return () => clearInterval(pollId);
  }, [isHunting, isPipelineRunning, isStopping]);

  const handleStartBootstrap = async () => {
    if (togglingHunt || isPipelineRunning || isHunting) return;
    setTogglingHunt(true);
    try {
      const ready = await collectionService.getSystemReadiness();
      setReadiness(ready);
      if (!ready.can_start) {
        const reason =
          ready.missing_requirements.join(' ') ||
          'Upload 1-4 resumes and configure 1-5 active Target Roles in Profile first.';
        appendLocalActivity(`[SETUP] ${reason}`, '#EF4444');
        setToast({ open: true, message: reason, severity: 'error' });
        return;
      }
      const res = await collectionService.startBootstrapCrawl();
      setSchedulerStatus(res);
      setReadiness((prev) =>
        prev
          ? {
              ...prev,
              is_running: res.is_running,
              active_phase: res.active_phase,
              active_mode: res.active_mode,
            }
          : prev
      );
      setSchedulerHint(res.message || null);
      setToast({
        open: true,
        message: '15-day Bootstrap Crawl started (Crawl -> Enrich -> AI Match).',
        severity: 'info',
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to start bootstrap crawl';
      appendLocalActivity(`[BOOTSTRAP] ${msg}`, '#EF4444');
      setToast({ open: true, message: msg, severity: 'error' });
    } finally {
      setTogglingHunt(false);
    }
  };

  const handleStopPipeline = async () => {
    if (togglingHunt) return;
    setTogglingHunt(true);
    setIsStopping(true);
    try {
      const [res, ready] = await Promise.all([
        collectionService.stopScheduler(),
        collectionService.getSystemReadiness().catch(() => null),
      ]);
      setSchedulerStatus(res);
      setIsHunting(res.active);
      setSchedulerHint(res.message || null);
      if (ready) {
        setReadiness(ready);
      }
      if (!res.is_running) {
        setIsStopping(false);
      }
      setToast({
        open: true,
        message: res.is_running
          ? 'Stop requested — halting cleanly after current step.'
          : 'Crawl pipeline stopped cleanly.',
        severity: 'info',
      });
    } catch (err) {
      setIsStopping(false);
      const msg = err instanceof Error ? err.message : 'Failed to stop pipeline';
      appendLocalActivity(`[STOP] ${msg}`, '#EF4444');
      setToast({ open: true, message: msg, severity: 'error' });
    } finally {
      setTogglingHunt(false);
    }
  };

  const handleStartIncremental = async () => {
    if (togglingHunt) return;
    setTogglingHunt(true);
    try {
      const ready = await collectionService.getSystemReadiness();
      setReadiness(ready);
      if (!ready.can_start) {
        const reason =
          ready.missing_requirements.join(' ') ||
          'Configure 1-4 resumes and 1-5 active Target Roles in Profile first.';
        appendLocalActivity(`[READINESS] ${reason}`, '#EF4444');
        setToast({ open: true, message: reason, severity: 'error' });
        return;
      }
      if (!ready.is_bootstrap_complete) {
        setToast({
          open: true,
          message: 'Please run the 15-day Bootstrap Crawl first before starting daily Incremental Crawl.',
          severity: 'info',
        });
        return;
      }
      const res = await collectionService.startScheduler();
      setSchedulerStatus(res);
      setIsHunting(res.active);
      setSchedulerHint(res.message || null);
      setReadiness((prev) => (prev ? { ...prev, scheduler_active: res.active } : prev));
      setToast({
        open: true,
        message: res.message || 'Incremental daily crawl scheduler started.',
        severity: 'success',
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to start incremental scheduler';
      appendLocalActivity(`[SCHEDULER] ${msg}`, '#EF4444');
      setToast({ open: true, message: msg, severity: 'error' });
    } finally {
      setTogglingHunt(false);
    }
  };

  const handleToggleHunt = async () => {
    if (isHunting || isPipelineRunning) {
      await handleStopPipeline();
    } else {
      await handleStartIncremental();
    }
  };

  const handleSyncTelemetry = () => {
    void loadDashboardData(true);
    appendLocalActivity('[SYNC] Pipeline state refreshed from database.');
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
      appendLocalActivity(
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
          isRunning={isPipelineRunning}
          isStopping={isStopping}
          isToggling={togglingHunt}
          canStart={readiness?.can_start ?? true}
          isBootstrapComplete={readiness?.is_bootstrap_complete ?? false}
          activePhase={activePhase}
          activeMode={activeMode}
          schedulerStatus={schedulerStatus}
          onToggleHunt={handleToggleHunt}
          onStartBootstrap={handleStartBootstrap}
          activities={activities}
          statusHint={schedulerHint}
          emailSyncInfo={{ enabled: true, lastSync }}
          onSyncEmails={handleSyncTelemetry}
          isSyncing={refreshing}
        />

        {/* GUIDED ONBOARDING & TWO-STAGE BOOTSTRAP / INCREMENTAL BANNER */}
        <CrawlGuideBanner
          readiness={readiness}
          isHunting={isHunting}
          isRunning={isPipelineRunning}
          isStopping={isStopping}
          isActionPending={togglingHunt}
          activePhase={activePhase}
          activeMode={activeMode}
          statusHint={schedulerHint}
          onStartBootstrap={handleStartBootstrap}
          onStartIncremental={handleStartIncremental}
          onStopPipeline={handleStopPipeline}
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
        <NotificationSnackbar
          open={toast.open}
          message={toast.message}
          severity={toast.severity}
          onClose={() => setToast((prev) => ({ ...prev, open: false }))}
        />
      </Box>
    </AppLayout>
  );
}
