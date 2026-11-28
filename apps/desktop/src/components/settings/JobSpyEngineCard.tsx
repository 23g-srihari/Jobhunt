import { useState, useEffect, useCallback } from 'react';
import { Box, Typography, Button, CircularProgress, Alert, Tooltip, IconButton } from '@mui/material';
import SystemUpdateAltIcon from '@mui/icons-material/SystemUpdateAlt';
import RefreshIcon from '@mui/icons-material/Refresh';
import WarningAmberIcon from '@mui/icons-material/WarningAmber';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import NotificationsActiveIcon from '@mui/icons-material/NotificationsActive';
import StopCircleOutlinedIcon from '@mui/icons-material/StopCircleOutlined';
import {
  collectionService,
  PatchUpgradeResponse,
  SourcesQuarantineStatusResponse,
} from '@/services/collectionService';
import { useNotifications } from '@/context/NotificationContext';
import {
  SettingCard,
  StatusBadge,
  ACCENT,
  TEXT,
  TEXT_SEC,
  TEXT_MUTE,
} from './SettingsComponents';

interface JobSpyEngineCardProps {
  onFeedback: (feedback: { message: string; severity: 'success' | 'error' }) => void;
}

function formatUpgradeMessage(res: PatchUpgradeResponse): string {
  const versionChanged = res.previous_version !== res.current_version;

  if (res.status === 'NO_PATCH_AVAILABLE') {
    return `python-jobspy is already up to date (v${res.current_version})`;
  }
  if (res.status === 'PATCH_VERIFIED') {
    if (versionChanged && res.units_unquarantined > 0) {
      return `Updated v${res.previous_version} → v${res.current_version} and restored ${res.units_unquarantined} unit(s)`;
    }
    if (versionChanged) {
      return `Updated python-jobspy v${res.previous_version} → v${res.current_version}`;
    }
    if (res.units_unquarantined > 0) {
      return `Verification passed — restored ${res.units_unquarantined} quarantined unit(s)`;
    }
    return `All scraper boards verified healthy (v${res.current_version})`;
  }
  return res.message || `Scraper check finished (${res.status})`;
}

export function JobSpyEngineCard({ onFeedback }: JobSpyEngineCardProps) {
  const [statusData, setStatusData] = useState<SourcesQuarantineStatusResponse | null>(null);
  const [loadingStatus, setLoadingStatus] = useState(true);
  const [upgrading, setUpgrading] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [inlineResult, setInlineResult] = useState<{
    severity: 'success' | 'error';
    text: string;
  } | null>(null);
  const {
    codeRed,
    isCodeRedSubmitting,
    triggerTestCodeRed,
    stopAndAcknowledgeCodeRed,
  } = useNotifications();

  const loadSourcesStatus = useCallback(async () => {
    setLoadingStatus(true);
    setStatusError(null);
    try {
      const data = await collectionService.getSourcesStatus();
      setStatusData(data);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Could not fetch scraper status';
      setStatusError(msg);
    } finally {
      setLoadingStatus(false);
    }
  }, []);

  useEffect(() => {
    loadSourcesStatus();
  }, [loadSourcesStatus]);

  const handleAction = async (forceProbe: boolean) => {
    if (forceProbe) {
      setVerifying(true);
    } else {
      setUpgrading(true);
    }
    setInlineResult(null);

    try {
      const res = await collectionService.upgradeAndVerifySources({ force_probe: forceProbe });
      await loadSourcesStatus();

      const isErrorOutcome = res.status === 'UPGRADE_FAILED' || res.status === 'PATCH_PROBE_FAILED';
      const friendlyMessage = formatUpgradeMessage(res);
      const versionChanged = res.previous_version !== res.current_version;

      if (isErrorOutcome || versionChanged || res.units_unquarantined > 0) {
        setInlineResult({
          severity: isErrorOutcome ? 'error' : 'success',
          text: friendlyMessage,
        });
      }

      onFeedback({
        message: friendlyMessage,
        severity: isErrorOutcome ? 'error' : 'success',
      });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to update python-jobspy';
      setInlineResult({ severity: 'error', text: msg });
      onFeedback({ message: msg, severity: 'error' });
    } finally {
      setUpgrading(false);
      setVerifying(false);
    }
  };

  const sources = statusData?.sources ?? [];
  const quarantinedCount = sources.filter((s) => s.is_quarantined).length;
  const versionLabel = statusData?.jobspy_version
    ? `v${statusData.jobspy_version}`
    : loadingStatus
      ? 'CHECKING...'
      : 'OFFLINE';
  const isHealthy = Boolean(statusData) && quarantinedCount === 0 && !statusError;
  const busy = upgrading || verifying;
  const showCodeRedButton = codeRed.active || import.meta.env.DEV;

  return (
    <SettingCard>
      {/* Header Row */}
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1.5, gap: 2, flexWrap: 'wrap' }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
          <SystemUpdateAltIcon sx={{ color: ACCENT, fontSize: 20 }} />
          <Typography
            sx={{
              fontFamily: "'Chakra Petch', sans-serif",
              fontWeight: 700,
              fontSize: '1rem',
              color: TEXT,
            }}
          >
            SCRAPER ENGINE (PYTHON-JOBSPY)
          </Typography>
        </Box>

        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <StatusBadge
            active={isHealthy}
            label={quarantinedCount > 0 ? `${versionLabel} · ${quarantinedCount} QUARANTINED` : versionLabel}
          />
          <Tooltip title="Refresh status">
            <span>
              <IconButton
                size="small"
                onClick={loadSourcesStatus}
                disabled={loadingStatus || busy}
                sx={{ color: TEXT_SEC, '&:hover': { color: ACCENT } }}
              >
                {loadingStatus ? (
                  <CircularProgress size={14} sx={{ color: ACCENT }} />
                ) : (
                  <RefreshIcon sx={{ fontSize: 16 }} />
                )}
              </IconButton>
            </span>
          </Tooltip>
        </Box>
      </Box>

      <Typography sx={{ color: TEXT_SEC, fontSize: '0.8rem', mb: 2, lineHeight: 1.5 }}>
        Keep <strong style={{ color: TEXT }}>python-jobspy</strong> updated when job boards change layout, or verify quarantined sources.
      </Typography>

      {statusError && (
        <Alert
          severity="warning"
          sx={{
            mb: 2,
            backgroundColor: 'rgba(245, 158, 11, 0.08)',
            border: '1px solid rgba(245, 158, 11, 0.3)',
            color: '#FCD34D',
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: '0.75rem',
          }}
        >
          Unable to read JobSpy status: {statusError}
        </Alert>
      )}

      {/* Source Health Strip + Actions */}
      <Box
        sx={{
          display: 'grid',
          gridTemplateColumns: { xs: '1fr', sm: 'repeat(3, 1fr)' },
          gap: 1.25,
          mb: 2,
        }}
      >
        {(sources.length > 0
          ? sources
          : [
              { source: 'linkedin', is_quarantined: false, reason: null, failures: 0 },
              { source: 'indeed', is_quarantined: false, reason: null, failures: 0 },
              { source: 'naukri', is_quarantined: false, reason: null, failures: 0 },
            ]
        ).map((src) => {
          const quarantined = src.is_quarantined;
          return (
            <Tooltip
              key={src.source}
              title={quarantined && src.reason ? src.reason : `${src.source.toUpperCase()} collector posture`}
            >
              <Box
                sx={{
                  px: 1.5,
                  py: 1.1,
                  backgroundColor: '#0A0A0A',
                  border: `1px solid ${quarantined ? 'rgba(239, 68, 68, 0.35)' : 'rgba(255, 255, 255, 0.08)'}`,
                  borderRadius: 1,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 1,
                }}
              >
                <Typography
                  sx={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.74rem',
                    fontWeight: 700,
                    color: TEXT,
                    textTransform: 'uppercase',
                  }}
                >
                  {src.source}
                </Typography>

                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.6 }}>
                  {quarantined ? (
                    <WarningAmberIcon sx={{ fontSize: 14, color: '#EF4444' }} />
                  ) : (
                    <CheckCircleOutlineIcon sx={{ fontSize: 14, color: statusData ? '#22C55E' : TEXT_MUTE }} />
                  )}
                  <Typography
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.65rem',
                      fontWeight: 800,
                      color: quarantined ? '#EF4444' : statusData ? '#22C55E' : TEXT_SEC,
                    }}
                  >
                    {quarantined
                      ? `QUARANTINED (${src.failures})`
                      : statusData
                        ? 'HEALTHY'
                        : 'UNKNOWN'}
                  </Typography>
                </Box>
              </Box>
            </Tooltip>
          );
        })}
      </Box>

      {/* Inline Alert only on real upgrades, restored boards, or errors */}
      {inlineResult && (
        <Alert
          severity={inlineResult.severity}
          onClose={() => setInlineResult(null)}
          sx={{
            mb: 2,
            backgroundColor:
              inlineResult.severity === 'error'
                ? 'rgba(239, 68, 68, 0.08)'
                : 'rgba(34, 197, 94, 0.08)',
            border: `1px solid ${
              inlineResult.severity === 'error'
                ? 'rgba(239, 68, 68, 0.3)'
                : 'rgba(34, 197, 94, 0.3)'
            }`,
            color: '#E5E7EB',
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: '0.75rem',
          }}
        >
          {inlineResult.text}
        </Alert>
      )}

      {/* Action Row */}
      <Box
        sx={{
          display: 'flex',
          justifyContent: showCodeRedButton ? 'space-between' : 'flex-end',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: 1.25,
        }}
      >
        {showCodeRedButton && (
          <Button
            size="small"
            variant={codeRed.active ? 'contained' : 'outlined'}
            startIcon={
              codeRed.active ? (
                <StopCircleOutlinedIcon sx={{ fontSize: 15 }} />
              ) : (
                <NotificationsActiveIcon sx={{ fontSize: 15 }} />
              )
            }
            onClick={() =>
              void (codeRed.active ? stopAndAcknowledgeCodeRed() : triggerTestCodeRed())
            }
            disabled={isCodeRedSubmitting}
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.7rem',
              fontWeight: 800,
              px: 1.75,
              py: 0.65,
              ...(codeRed.active
                ? {
                    backgroundColor: '#EF4444',
                    color: '#FFFFFF',
                    '&:hover': { backgroundColor: '#DC2626' },
                  }
                : {
                    borderColor: 'rgba(239, 68, 68, 0.45)',
                    color: '#FCA5A5',
                    '&:hover': {
                      borderColor: '#EF4444',
                      backgroundColor: 'rgba(239, 68, 68, 0.12)',
                    },
                  }),
            }}
          >
            {codeRed.active ? 'STOP CODE RED' : 'START CODE RED'}
          </Button>
        )}

        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25 }}>
          <Button
            size="small"
            variant="outlined"
            onClick={() => handleAction(true)}
            disabled={busy}
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.72rem',
              fontWeight: 700,
              px: 2,
              py: 0.7,
              borderColor: 'rgba(255, 255, 255, 0.15)',
              color: TEXT,
              '&:hover': { borderColor: ACCENT, backgroundColor: 'rgba(255, 77, 0, 0.06)' },
            }}
          >
            {verifying ? 'VERIFYING...' : 'VERIFY'}
          </Button>

          <Button
            size="small"
            variant="contained"
            onClick={() => handleAction(false)}
            disabled={busy}
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.72rem',
              fontWeight: 800,
              px: 2.25,
              py: 0.7,
              backgroundColor: ACCENT,
              color: '#fff',
              '&:hover': { backgroundColor: '#e04300' },
            }}
          >
            {upgrading ? 'UPDATING...' : 'UPDATE'}
          </Button>
        </Box>
      </Box>
    </SettingCard>
  );
}
