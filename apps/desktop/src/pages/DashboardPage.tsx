import { useEffect, useMemo, useState } from 'react';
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
import { matchingService } from '@/services';
import { Activity, Job, JobStatus } from '@/types/job';

const KANBAN_STATUS_ORDER: JobStatus[] = [
  'SCREENING',
  'TECHNICAL',
  'ACCEPTED',
  'REJECTED',
];

const DEV_MOCK_MODULES = import.meta.env.DEV
  ? import.meta.glob<{
      MOCK_DASHBOARD_JOBS?: Job[];
      MOCK_DASHBOARD_ACTIVITIES?: Activity[];
    }>('/src/mocks/dashboard.ts')
  : {};

function groupJobsByCompany(stageJobs: Job[]): KanbanCompanyGroup[] {
  const byCompany = new Map<string, { displayCompany: string; jobs: Job[] }>();

  for (const job of stageJobs) {
    const rawName = (job.company || 'Unknown Company').trim();
    const key = rawName.toLowerCase();
    const existing = byCompany.get(key);
    if (existing) {
      existing.jobs.push(job);
    } else {
      byCompany.set(key, { displayCompany: rawName, jobs: [job] });
    }
  }

  return Array.from(byCompany.values())
    .map(({ displayCompany, jobs }) => {
      const sorted = [...jobs].sort((a, b) => b.matchScore - a.matchScore);
      return {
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
  const [activities, setActivities] = useState<Activity[]>([]);
  const [matchThreshold, setMatchThreshold] = useState<number>(70);
  const [isHunting, setIsHunting] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [lastSync, setLastSync] = useState(() => new Date().toISOString());

  useEffect(() => {
    let cancelled = false;

    void matchingService
      .getSettings()
      .then((settings) => {
        if (!cancelled && typeof settings.match_threshold === 'number') {
          setMatchThreshold(settings.match_threshold);
        }
      })
      .catch(() => {});

    if (import.meta.env.DEV) {
      const loader = DEV_MOCK_MODULES['/src/mocks/dashboard.ts'];
      if (loader) {
        void loader().then((mod) => {
          if (cancelled) return;
          if (Array.isArray(mod.MOCK_DASHBOARD_JOBS)) {
            setJobs(mod.MOCK_DASHBOARD_JOBS);
          }
          if (Array.isArray(mod.MOCK_DASHBOARD_ACTIVITIES)) {
            setActivities(mod.MOCK_DASHBOARD_ACTIVITIES);
          }
        });
      }
    }

    return () => {
      cancelled = true;
    };
  }, []);

  const [selectedCompanyJobs, setSelectedCompanyJobs] = useState<Job[]>([]);
  const [initialJobId, setInitialJobId] = useState<string | null>(null);
  const [sidePanelOpen, setSidePanelOpen] = useState(false);
  const [selectedColumn, setSelectedColumn] = useState<string | null>('SCREENING');
  const [toast, setToast] = useState<{ open: boolean; message: string; severity: 'success' | 'info' }>({
    open: false,
    message: '',
    severity: 'info',
  });

  const appendActivity = (description: string, color = '#FF4D00') => {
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
  };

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
    const now = new Date().toISOString();
    setLastSync(now);
    appendActivity('[SYNC] Telemetry counters synchronized.');
    setToast({ open: true, message: 'Telemetry synchronized.', severity: 'success' });
  };

  const handleRefresh = () => {
    setRefreshing(true);
    setLastSync(new Date().toISOString());
    appendActivity('[REFRESH] Pipeline metrics refreshed.');
    setTimeout(() => {
      setRefreshing(false);
      setToast({ open: true, message: 'Telemetry updated.', severity: 'success' });
    }, 250);
  };

  const handleMoveCompanyStage = (company: string, sourceStatus: JobStatus, targetStatus: JobStatus) => {
    const targetNorm = company.trim().toLowerCase();
    let movedCount = 0;

    setJobs((prev) =>
      prev.map((job) => {
        const matchesCompany = job.company.trim().toLowerCase() === targetNorm;
        if (matchesCompany && job.status === sourceStatus) {
          movedCount += 1;
          return {
            ...job,
            status: targetStatus,
          };
        }
        return job;
      })
    );

    const label = JOB_STATUSES[targetStatus]?.label || targetStatus;
    appendActivity(
      `[PIPELINE] Moved ${company} (${Math.max(1, movedCount)} role${movedCount === 1 ? '' : 's'}) -> ${label.toUpperCase()}.`
    );
    setToast({ open: true, message: `${company} moved to ${label}`, severity: 'success' });
  };

  const handleCompanyClick = (company: string, primaryJobId: string) => {
    const targetNorm = company.trim().toLowerCase();
    const companyJobs = jobs.filter((j) => j.company.trim().toLowerCase() === targetNorm);
    if (companyJobs.length === 0) return;
    setSelectedCompanyJobs(companyJobs);
    setInitialJobId(primaryJobId);
    setSidePanelOpen(true);
  };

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
        <PipelineTelemetryGrid jobs={jobs} matchThreshold={matchThreshold} />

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
