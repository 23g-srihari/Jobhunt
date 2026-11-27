import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Box, CircularProgress, Stack } from '@mui/material';
import dayjs from 'dayjs';
import AppLayout from '@/components/layout/AppLayout';
import NotificationSnackbar from '@/components/common/NotificationSnackbar';
import {
  ActivityTimeline,
  BoardBreakdownDrawer,
  ConsoleScope,
  LogFilter,
  MissionArchive,
  SessionHero,
  SessionList,
  StrategyBreakdown,
} from '@/components/hunt-logs';
import { ApiError } from '@/services/client';
import {
  collectionService,
  HuntActivityItem,
  HuntSession,
  HuntStorageStats,
  LogEventItem,
} from '@/services/collectionService';

const LOG_FETCH_LIMIT = 500;

const REFRESH_SOURCES = new Set([
  'ORCHESTRATOR',
  'SCHEDULER',
  'COLLECTOR',
  'LINKEDIN',
  'INDEED',
  'NAUKRI',
  'ENRICHER',
  'STORAGE',
]);

function toLocalDateKey(rawTimestamp: string | undefined): string {
  if (!rawTimestamp) return '';
  const parsed = dayjs(rawTimestamp);
  return parsed.isValid() ? parsed.format('YYYY-MM-DD') : rawTimestamp.slice(0, 10);
}

function mergeUniqueActivities(
  incoming: HuntActivityItem[],
  existing: HuntActivityItem[],
  limit = LOG_FETCH_LIMIT
): HuntActivityItem[] {
  const result = [...existing];
  for (let i = incoming.length - 1; i >= 0; i -= 1) {
    const candidate = incoming[i];
    const normSrc = candidate.source.toUpperCase();
    const exists = result.some(
      (a) =>
        a.id === candidate.id ||
        (a.source.toUpperCase() === normSrc &&
          a.message === candidate.message &&
          a.timestamp === candidate.timestamp)
    );
    if (!exists) {
      result.unshift(candidate);
    }
  }
  return result.slice(0, limit);
}

interface InspectedBoardState {
  sessionId: string;
  source: string;
  slotLabel?: string;
}

export default function HuntLogsPage() {
  const [sessions, setSessions] = useState<HuntSession[]>([]);
  const [activitiesByDate, setActivitiesByDate] = useState<Record<string, HuntActivityItem[]>>({});
  const [allActivities, setAllActivities] = useState<HuntActivityItem[]>([]);
  const [storageStats, setStorageStats] = useState<HuntStorageStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingActivities, setLoadingActivities] = useState(true);
  const [purging, setPurging] = useState(false);
  const [liveConnected, setLiveConnected] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [consoleDate, setConsoleDate] = useState<string | null>(null);
  const [consoleScope, setConsoleScope] = useState<ConsoleScope>('DAY');
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [inspectedBoard, setInspectedBoard] = useState<InspectedBoardState | null>(null);
  const [logFilter, setLogFilter] = useState<LogFilter>('ALL');
  const [isPaused, setIsPaused] = useState(false);
  const [queuedCount, setQueuedCount] = useState(0);
  const [freshIds, setFreshIds] = useState<Set<string>>(() => new Set());
  const [toast, setToast] = useState<{
    open: boolean;
    message: string;
    severity: 'success' | 'info' | 'warning' | 'error';
  }>({
    open: false,
    message: '',
    severity: 'info',
  });

  const sseRefreshTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const selectedIdsRef = useRef<string[]>([]);
  const activeLogDateRef = useRef<string | null>(null);
  const consoleScopeRef = useRef<ConsoleScope>('DAY');
  const isPausedRef = useRef(false);
  const wasDisconnectedRef = useRef(false);
  const fetchSeqRef = useRef(0);
  const queuedEventsRef = useRef<HuntActivityItem[]>([]);
  const consoleBoxRef = useRef<HTMLDivElement>(null);

  const activeLogDate = useMemo(() => {
    if (selectedIds.length === 0) return null;
    if (selectedIds.length === 1) return selectedIds[0];
    if (consoleDate && selectedIds.includes(consoleDate)) return consoleDate;
    return selectedIds[0];
  }, [selectedIds, consoleDate]);

  selectedIdsRef.current = selectedIds;
  activeLogDateRef.current = activeLogDate;
  consoleScopeRef.current = consoleScope;
  isPausedRef.current = isPaused;

  const consoleActivities = useMemo(() => {
    if (consoleScope === 'ALL' || !activeLogDate) {
      return allActivities;
    }
    return activitiesByDate[activeLogDate] || [];
  }, [consoleScope, activeLogDate, allActivities, activitiesByDate]);

  const markFreshBriefly = useCallback((ids: string[]) => {
    if (ids.length === 0) return;
    setFreshIds((prev) => {
      const next = new Set(prev);
      for (const id of ids) next.add(id);
      return next;
    });
    setTimeout(() => {
      setFreshIds((prev) => {
        const next = new Set(prev);
        for (const id of ids) next.delete(id);
        return next;
      });
    }, 1800);
  }, []);

  const fetchStorageStats = useCallback(async () => {
    try {
      const stats = await collectionService.getHuntStorageStats();
      setStorageStats(stats);
    } catch {
      // Secondary stat fetch; primary fetches surface backend errors
    }
  }, []);

  const fetchSessions = useCallback(async (showToast = false) => {
    try {
      setLoading(true);
      const data = await collectionService.getHuntSessions(30);
      setSessions(data);
      setSelectedIds((prev) => {
        const valid = prev.filter((id) => data.some((s) => s.id === id));
        if (valid.length > 0) return valid;
        return data.length > 0 ? [data[0].id] : [];
      });
      if (showToast) {
        setToast({ open: true, message: 'Hunt logs synced with SQLite.', severity: 'success' });
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to load hunt logs';
      setToast({ open: true, message: msg, severity: 'error' });
    } finally {
      setLoading(false);
    }
  }, []);

  const fetchActivities = useCallback(async () => {
    const seq = ++fetchSeqRef.current;
    try {
      setLoadingActivities(true);
      const shouldFetchAll = consoleScope === 'ALL' || selectedIds.length === 0;
      const [dateEntries, recentAll] = await Promise.all([
        Promise.all(
          selectedIds.map(async (dateId) => {
            const items = await collectionService.getHuntActivities(LOG_FETCH_LIMIT, dateId);
            return [dateId, items] as const;
          })
        ),
        shouldFetchAll
          ? collectionService.getHuntActivities(LOG_FETCH_LIMIT, undefined)
          : Promise.resolve(null),
      ]);

      if (seq !== fetchSeqRef.current) return;

      if (dateEntries.length > 0) {
        setActivitiesByDate((prev) => {
          const next = { ...prev };
          for (const [dateId, items] of dateEntries) {
            next[dateId] = items;
          }
          return next;
        });
      }
      if (recentAll !== null) {
        setAllActivities(recentAll);
      }
    } catch (err) {
      if (seq !== fetchSeqRef.current) return;
      const msg = err instanceof Error ? err.message : 'Failed to load log stream';
      setToast({ open: true, message: msg, severity: 'error' });
    } finally {
      if (seq === fetchSeqRef.current) {
        setLoadingActivities(false);
      }
    }
  }, [selectedIds, consoleScope]);

  useEffect(() => {
    void fetchSessions(false);
    void fetchStorageStats();
  }, [fetchSessions, fetchStorageStats]);

  useEffect(() => {
    void fetchActivities();
  }, [fetchActivities]);

  const applyEventsToState = useCallback(
    (items: HuntActivityItem[]) => {
      if (items.length === 0) return;

      setAllActivities((prev) => mergeUniqueActivities(items, prev, LOG_FETCH_LIMIT));

      const grouped: Record<string, HuntActivityItem[]> = {};
      for (const item of items) {
        const eventDate = toLocalDateKey(item.timestamp);
        if (!eventDate) continue;
        if (!grouped[eventDate]) grouped[eventDate] = [];
        grouped[eventDate].push(item);
      }

      const relevantDates = Object.keys(grouped).filter(
        (d) => selectedIdsRef.current.includes(d) || d === activeLogDateRef.current
      );
      if (relevantDates.length > 0) {
        setActivitiesByDate((prev) => {
          const next = { ...prev };
          for (const d of relevantDates) {
            next[d] = mergeUniqueActivities(grouped[d], prev[d] || [], LOG_FETCH_LIMIT);
          }
          return next;
        });
      }

      const currentDay = activeLogDateRef.current;
      const visibleIds = items
        .filter((item) => {
          if (consoleScopeRef.current === 'ALL' || !currentDay) return true;
          const eventDate = toLocalDateKey(item.timestamp);
          return !eventDate || eventDate === currentDay;
        })
        .map((item) => item.id);
      markFreshBriefly(visibleIds);
    },
    [markFreshBriefly]
  );

  useEffect(() => {
    const streamUrl = collectionService.getLogStreamUrl();
    const eventSource = new EventSource(streamUrl);

    eventSource.onopen = () => {
      setLiveConnected(true);
      if (wasDisconnectedRef.current) {
        wasDisconnectedRef.current = false;
        void fetchSessions(false);
        void fetchActivities();
        void fetchStorageStats();
      }
    };

    eventSource.onerror = () => {
      setLiveConnected(false);
      wasDisconnectedRef.current = true;
    };

    eventSource.onmessage = (event) => {
      setLiveConnected(true);
      try {
        const parsed = JSON.parse(event.data) as LogEventItem;
        if (!parsed || !parsed.message) return;

        const normalizedSource = (parsed.source || 'SYSTEM').toUpperCase();
        const normalizedLevel = (parsed.level || 'INFO').toUpperCase();
        const newItem: HuntActivityItem = {
          id: `sse-${parsed.timestamp}-${normalizedSource}-${parsed.message}`,
          timestamp: parsed.timestamp,
          level: normalizedLevel,
          source: normalizedSource,
          message: parsed.message,
        };

        const currentDay = activeLogDateRef.current;
        const eventDate = toLocalDateKey(parsed.timestamp);
        const matchesRelevant =
          consoleScopeRef.current === 'ALL' ||
          !currentDay ||
          !eventDate ||
          selectedIdsRef.current.includes(eventDate);

        if (isPausedRef.current) {
          if (matchesRelevant) {
            queuedEventsRef.current = [newItem, ...queuedEventsRef.current].slice(0, LOG_FETCH_LIMIT);
            setQueuedCount(queuedEventsRef.current.length);
          }
          return;
        }

        applyEventsToState([newItem]);

        const msg = parsed.message.toLowerCase();
        const isAlert = normalizedLevel === 'ERROR' || normalizedLevel === 'WARNING';
        const isAiMilestone =
          normalizedSource === 'AI_MATCHER' &&
          (msg.includes('finished') ||
            msg.includes('completed') ||
            msg.includes('approved') ||
            msg.includes('halted'));
        if (isAlert || REFRESH_SOURCES.has(normalizedSource) || isAiMilestone) {
          if (sseRefreshTimerRef.current) clearTimeout(sseRefreshTimerRef.current);
          sseRefreshTimerRef.current = setTimeout(() => {
            void fetchSessions(false);
            void fetchStorageStats();
          }, 1200);
        }
      } catch {
        // Ignore keep-alive or malformed SSE frames
      }
    };

    return () => {
      if (sseRefreshTimerRef.current) clearTimeout(sseRefreshTimerRef.current);
      eventSource.close();
      setLiveConnected(false);
    };
  }, [applyEventsToState, fetchActivities, fetchSessions, fetchStorageStats]);

  const handleToggleSession = (id: string) => {
    queuedEventsRef.current = [];
    setQueuedCount(0);
    setConsoleScope('DAY');
    setInspectedBoard(null);
    setSelectedIds((prev) => {
      if (prev.includes(id)) {
        if (prev.length === 1) return prev;
        return prev.filter((item) => item !== id);
      }
      if (prev.length < 2) {
        return [...prev, id];
      }
      return [prev[0], id];
    });
  };

  const handleClearComparison = () => {
    queuedEventsRef.current = [];
    setQueuedCount(0);
    setInspectedBoard(null);
    setSelectedIds((prev) => prev.slice(0, 1));
  };

  const handleTogglePause = () => {
    if (!isPaused) {
      setIsPaused(true);
      return;
    }
    setIsPaused(false);
    const pending = queuedEventsRef.current;
    queuedEventsRef.current = [];
    setQueuedCount(0);
    if (pending.length > 0) {
      applyEventsToState(pending);
      void fetchSessions(false);
      void fetchStorageStats();
    }
  };

  const handleFilterBoardLogs = (source: LogFilter, dateId: string) => {
    setConsoleDate(dateId);
    setConsoleScope('DAY');
    setLogFilter(source);
    setInspectedBoard(null);
    setTimeout(() => {
      consoleBoxRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 120);
  };

  const handlePurgeStorage = async () => {
    try {
      setPurging(true);
      const res = await collectionService.purgeHuntStorage(20);
      await Promise.all([fetchSessions(false), fetchActivities(), fetchStorageStats()]);
      setToast({
        open: true,
        message: `Purged ${res.purged_jobs} jobs and ${res.purged_logs} logs (>20d) and compacted SQLite.`,
        severity: 'success',
      });
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setToast({
          open: true,
          message: err.message || 'Cannot purge SQLite while a hunt sweep is running.',
          severity: 'warning',
        });
      } else {
        const msg = err instanceof Error ? err.message : 'Failed to compact SQLite storage';
        setToast({ open: true, message: msg, severity: 'error' });
      }
    } finally {
      setPurging(false);
    }
  };

  const selectedSessions = useMemo(
    () =>
      selectedIds
        .map((id) => sessions.find((s) => s.id === id))
        .filter((s): s is HuntSession => Boolean(s)),
    [sessions, selectedIds]
  );
  const isComparing = selectedSessions.length === 2;

  const drawerSession = useMemo(() => {
    if (!inspectedBoard) return null;
    return selectedSessions.find((s) => s.id === inspectedBoard.sessionId) || null;
  }, [inspectedBoard, selectedSessions]);

  return (
    <AppLayout
      onRefresh={() => {
        void fetchSessions(true);
        void fetchActivities();
        void fetchStorageStats();
      }}
      isLoading={loading}
    >
      <Box sx={{ py: 0.5, px: { xs: 0.5, sm: 1.5 }, maxWidth: 1480, mx: 'auto' }}>
        <SessionList
          sessions={sessions}
          selectedIds={selectedIds}
          onToggleSession={handleToggleSession}
          onClearComparison={handleClearComparison}
          liveConnected={liveConnected}
          isPaused={isPaused}
          onOpenArchive={() => setArchiveOpen(true)}
          storageStats={storageStats}
        />

        {loading && sessions.length === 0 ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}>
            <CircularProgress size={30} sx={{ color: '#FF4D00' }} />
          </Box>
        ) : (
          <Stack spacing={2}>
            {selectedSessions.length === 1 && (
              <>
                <SessionHero
                  session={selectedSessions[0]}
                  dayActivities={activitiesByDate[selectedSessions[0].id] || []}
                />
                <StrategyBreakdown
                  session={selectedSessions[0]}
                  dayActivities={activitiesByDate[selectedSessions[0].id] || []}
                  activeBoardSource={
                    inspectedBoard?.sessionId === selectedSessions[0].id ? inspectedBoard.source : null
                  }
                  onInspectBoard={(source) =>
                    setInspectedBoard((prev) =>
                      prev?.sessionId === selectedSessions[0].id && prev.source === source
                        ? null
                        : { sessionId: selectedSessions[0].id, source }
                    )
                  }
                />
              </>
            )}

            {isComparing && (
              <Box
                sx={{
                  display: 'grid',
                  gridTemplateColumns: { xs: '1fr', md: 'repeat(2, minmax(0, 1fr))' },
                  columnGap: 2,
                  rowGap: 1.5,
                  alignItems: 'stretch',
                }}
              >
                {selectedSessions.map((session, i) => {
                  const dayActs = activitiesByDate[session.id] || [];
                  return (
                    <Box key={`${session.id}-hero`} sx={{ order: { xs: i * 2 + 1, md: i + 1 }, minWidth: 0 }}>
                      <SessionHero
                        session={session}
                        dayActivities={dayActs}
                        slotLabel={`DAY ${i === 0 ? 'A' : 'B'}`}
                        compact
                      />
                    </Box>
                  );
                })}
                {selectedSessions.map((session, i) => {
                  const dayActs = activitiesByDate[session.id] || [];
                  const slotLabel = `DAY ${i === 0 ? 'A' : 'B'}`;
                  return (
                    <Box key={`${session.id}-boards`} sx={{ order: { xs: i * 2 + 2, md: i + 3 }, minWidth: 0 }}>
                      <StrategyBreakdown
                        session={session}
                        dayActivities={dayActs}
                        activeBoardSource={
                          inspectedBoard?.sessionId === session.id ? inspectedBoard.source : null
                        }
                        onInspectBoard={(source) =>
                          setInspectedBoard((prev) =>
                            prev?.sessionId === session.id && prev.source === source
                              ? null
                              : { sessionId: session.id, source, slotLabel }
                          )
                        }
                      />
                    </Box>
                  );
                })}
              </Box>
            )}

            <Box ref={consoleBoxRef}>
              <ActivityTimeline
                activities={consoleActivities}
                loading={loadingActivities}
                liveConnected={liveConnected}
                selectedDate={activeLogDate}
                consoleScope={consoleScope}
                onConsoleScopeChange={setConsoleScope}
                compareDateOptions={isComparing ? selectedSessions.map((s) => s.id) : []}
                onSwitchConsoleDate={(dateId) => {
                  setConsoleDate(dateId);
                  setConsoleScope('DAY');
                }}
                filter={logFilter}
                onFilterChange={setLogFilter}
                isPaused={isPaused}
                queuedCount={queuedCount}
                onTogglePause={handleTogglePause}
                freshIds={freshIds}
                onCopyFeedback={(message) =>
                  setToast({ open: true, message, severity: 'success' })
                }
              />
            </Box>
          </Stack>
        )}

        <BoardBreakdownDrawer
          open={Boolean(drawerSession && inspectedBoard)}
          onClose={() => setInspectedBoard(null)}
          session={drawerSession}
          dayActivities={drawerSession ? activitiesByDate[drawerSession.id] || [] : []}
          boardSource={inspectedBoard?.source || null}
          slotLabel={inspectedBoard?.slotLabel}
          onSelectBoard={(source) =>
            setInspectedBoard((prev) => (prev ? { ...prev, source } : null))
          }
          onFilterBoardLogs={handleFilterBoardLogs}
        />

        <MissionArchive
          open={archiveOpen}
          onClose={() => setArchiveOpen(false)}
          sessions={sessions}
          selectedIds={selectedIds}
          onSelectSession={(id) => {
            queuedEventsRef.current = [];
            setQueuedCount(0);
            setConsoleScope('DAY');
            setInspectedBoard(null);
            setSelectedIds([id]);
            setConsoleDate(id);
            setArchiveOpen(false);
          }}
          storageStats={storageStats}
          onPurgeStorage={() => void handlePurgeStorage()}
          purging={purging}
        />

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
