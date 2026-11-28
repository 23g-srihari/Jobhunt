import { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import {
  Box,
  Typography,
  CircularProgress,
  Button,
  TextField,
  Autocomplete,
  InputAdornment,
  IconButton,
  Alert,
  AlertColor,
  Switch,
  createFilterOptions,
} from '@mui/material';
import PsychologyIcon from '@mui/icons-material/Psychology';
import VpnKeyIcon from '@mui/icons-material/VpnKey';
import VisibilityIcon from '@mui/icons-material/Visibility';
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff';
import NetworkCheckIcon from '@mui/icons-material/NetworkCheck';
import RefreshIcon from '@mui/icons-material/Refresh';
import SearchIcon from '@mui/icons-material/Search';
import WarningAmberIcon from '@mui/icons-material/WarningAmber';
import TuneIcon from '@mui/icons-material/Tune';
import AddIcon from '@mui/icons-material/Add';
import RemoveIcon from '@mui/icons-material/Remove';
import EditIcon from '@mui/icons-material/Edit';
import CloseIcon from '@mui/icons-material/Close';
import CheckIcon from '@mui/icons-material/Check';
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline';
import LockOutlinedIcon from '@mui/icons-material/LockOutlined';
import LockOpenRoundedIcon from '@mui/icons-material/LockOpenRounded';
import SwapHorizIcon from '@mui/icons-material/SwapHoriz';
import ShieldRoundedIcon from '@mui/icons-material/ShieldRounded';
import PauseCircleOutlineRoundedIcon from '@mui/icons-material/PauseCircleOutlineRounded';
import PlayCircleOutlineRoundedIcon from '@mui/icons-material/PlayCircleOutlineRounded';
import AppLayout from '@/components/layout/AppLayout';
import NotificationSnackbar from '@/components/common/NotificationSnackbar';
import {
  collectionService,
  LogEventItem,
  matchingService,
  MatchingSettings,
  MatchingSettingsUpdatePayload,
  MatchingTokenUsageResponse,
  OpenRouterModelItem,
} from '@/services';
import {
  SectionHeader,
  SettingCard,
  StatusBadge,
  ACCENT,
  TEXT,
  TEXT_SEC,
  TEXT_MUTE,
} from '@/components/settings/SettingsComponents';
import { JobSpyEngineCard } from '@/components/settings/JobSpyEngineCard';
import { MasterPinCard } from '@/components/settings/MasterPinCard';

const HYBRID_LOCKED_CONCURRENCY = 3;
const FREE_ONLY_MAX_CONCURRENCY = 3;
const DEFAULT_SPEND_CAP_USD = 10;
const MIN_SPEND_CAP_USD = 0.5;
const MAX_SPEND_CAP_USD = 500;
const SPEND_CAP_PRESETS = [1, 2, 5, 10, 25];

export interface ModelOption {
  id: string;
  name: string;
  provider: string;
  contextLength?: number;
  promptPricePerM?: number;
  cachedPricePerM?: number;
  completionPricePerM?: number;
  supportsCaching?: boolean;
  isFree?: boolean;
}

export const POPULAR_FALLBACK_MODELS: ModelOption[] = [
  { id: 'deepseek/deepseek-chat', name: 'DeepSeek V3 (Recommended)', provider: 'DeepSeek', contextLength: 64000, promptPricePerM: 0.14, cachedPricePerM: 0.014, completionPricePerM: 0.28, supportsCaching: true, isFree: false },
  { id: 'deepseek/deepseek-r1', name: 'DeepSeek R1', provider: 'DeepSeek', contextLength: 64000, promptPricePerM: 0.55, cachedPricePerM: 0.14, completionPricePerM: 2.19, supportsCaching: true, isFree: false },
  { id: 'anthropic/claude-3.5-sonnet', name: 'Claude 3.5 Sonnet', provider: 'Anthropic', contextLength: 200000, promptPricePerM: 3.0, cachedPricePerM: 0.3, completionPricePerM: 15.0, supportsCaching: true, isFree: false },
  { id: 'anthropic/claude-3.5-haiku', name: 'Claude 3.5 Haiku', provider: 'Anthropic', contextLength: 200000, promptPricePerM: 0.8, cachedPricePerM: 0.08, completionPricePerM: 4.0, supportsCaching: true, isFree: false },
  { id: 'openai/gpt-4o', name: 'GPT-4o', provider: 'OpenAI', contextLength: 128000, promptPricePerM: 2.5, cachedPricePerM: 1.25, completionPricePerM: 10.0, supportsCaching: true, isFree: false },
  { id: 'openai/gpt-4o-mini', name: 'GPT-4o Mini', provider: 'OpenAI', contextLength: 128000, promptPricePerM: 0.15, cachedPricePerM: 0.075, completionPricePerM: 0.6, supportsCaching: true, isFree: false },
  { id: 'google/gemini-2.5-flash', name: 'Gemini 2.5 Flash', provider: 'Google', contextLength: 1048576, promptPricePerM: 0.1, cachedPricePerM: 0.025, completionPricePerM: 0.4, supportsCaching: true, isFree: false },
  { id: 'google/gemini-2.5-pro', name: 'Gemini 2.5 Pro', provider: 'Google', contextLength: 2097152, promptPricePerM: 1.25, cachedPricePerM: 0.3125, completionPricePerM: 5.0, supportsCaching: true, isFree: false },
  { id: 'openrouter/free', name: 'OpenRouter Free Router (Auto)', provider: 'OpenRouter', contextLength: 128000, promptPricePerM: 0.0, completionPricePerM: 0.0, supportsCaching: false, isFree: true },
  { id: 'meta-llama/llama-3.3-70b-instruct', name: 'Llama 3.3 70B', provider: 'Meta', contextLength: 131072, promptPricePerM: 0.12, completionPricePerM: 0.3, supportsCaching: false, isFree: false },
  { id: 'qwen/qwen-2.5-72b-instruct', name: 'Qwen 2.5 72B', provider: 'Qwen', contextLength: 131072, promptPricePerM: 0.35, completionPricePerM: 0.4, supportsCaching: false, isFree: false },
];

export function formatModelPrice(val?: number): string {
  if (val === undefined || val === null || isNaN(val) || val === 0) return '$0';
  const rounded = Number(val.toFixed(4));
  return `$${rounded}`;
}

function isFreeModelId(modelId: string, option?: ModelOption): boolean {
  if (option?.isFree) return true;
  const cleaned = modelId.trim().toLowerCase();
  return cleaned.endsWith(':free') || cleaned === 'openrouter/free';
}

function clampSpendCap(val: number): number {
  if (Number.isNaN(val)) return DEFAULT_SPEND_CAP_USD;
  return Math.round(Math.min(MAX_SPEND_CAP_USD, Math.max(MIN_SPEND_CAP_USD, val)) * 100) / 100;
}

export default function SettingsPage() {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [loadingModels, setLoadingModels] = useState(false);
  const [unlockingBudget, setUnlockingBudget] = useState(false);
  const [togglingFreeOnly, setTogglingFreeOnly] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const [isEditingKey, setIsEditingKey] = useState(false);

  const [hasApiKey, setHasApiKey] = useState(false);
  const [maskedKey, setMaskedKey] = useState('');
  const [openRouterKey, setOpenRouterKey] = useState('');
  const [selectedModel, setSelectedModel] = useState('deepseek/deepseek-chat');
  const [hybridModeEnabled, setHybridModeEnabled] = useState(false);
  const [manualFreeOnly, setManualFreeOnly] = useState(false);
  const [paidSpendCap, setPaidSpendCap] = useState<number>(DEFAULT_SPEND_CAP_USD);
  const [budgetInput, setBudgetInput] = useState<string>(String(DEFAULT_SPEND_CAP_USD));
  const [concurrency, setConcurrency] = useState<number>(5);
  const [matchThreshold, setMatchThreshold] = useState<number>(70);
  const [isModelAvailable, setIsModelAvailable] = useState<boolean | null>(null);
  const [usageState, setUsageState] = useState<MatchingTokenUsageResponse | null>(null);
  const [searchInputValue, setSearchInputValue] = useState('');
  const [availableModels, setAvailableModels] = useState<ModelOption[]>(POPULAR_FALLBACK_MODELS);

  const [feedback, setFeedback] = useState<{ message: string; severity: AlertColor } | null>(null);

  const saveTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refreshUsageState = useCallback(async () => {
    try {
      const usage = await matchingService.getTokenUsage();
      setUsageState(usage);
      if (usage.manual_free_only !== undefined) {
        setManualFreeOnly(usage.manual_free_only);
      }
      if (usage.paid_spend_cap_usd !== undefined) {
        setPaidSpendCap(usage.paid_spend_cap_usd);
        setBudgetInput(String(usage.paid_spend_cap_usd));
      }
    } catch (err) {
      console.warn('Could not fetch spend cap telemetry:', err);
    }
  }, []);

  const loadOpenRouterModels = useCallback(async (refresh = false) => {
    setLoadingModels(true);
    try {
      const dynamicModels: OpenRouterModelItem[] = await matchingService.listModels(refresh);
      if (dynamicModels && dynamicModels.length > 0) {
        const mapped: ModelOption[] = dynamicModels.map((m) => {
          const parts = m.id.split('/');
          const rawProvider = parts.length > 1 ? parts[0] : 'OpenRouter';
          const provider = rawProvider.charAt(0).toUpperCase() + rawProvider.slice(1);
          return {
            id: m.id,
            name: m.name || m.id,
            provider,
            contextLength: m.context_length,
            promptPricePerM: m.prompt_price_per_m,
            cachedPricePerM: m.cached_prompt_price_per_m,
            completionPricePerM: m.completion_price_per_m,
            supportsCaching: m.supports_caching,
            isFree: m.is_free,
          };
        });

        const popularIds = new Set(POPULAR_FALLBACK_MODELS.map((p) => p.id));
        const popularList = mapped.filter((m) => popularIds.has(m.id));
        const otherList = mapped.filter((m) => !popularIds.has(m.id));

        setAvailableModels([...popularList, ...otherList]);
      }
    } catch (err) {
      console.warn('Could not fetch dynamic models list from OpenRouter:', err);
    } finally {
      setLoadingModels(false);
    }
  }, []);

  const fetchSettings = useCallback(async () => {
    try {
      const data: MatchingSettings = await matchingService.getSettings();
      if (data) {
        setHasApiKey(data.has_api_key);
        setMaskedKey(data.masked_api_key);
        if (data.selected_model) {
          setSelectedModel(data.selected_model);
        }
        if (data.is_model_available !== undefined) {
          setIsModelAvailable(data.is_model_available);
        }
        if (data.hybrid_mode_enabled !== undefined) {
          setHybridModeEnabled(data.hybrid_mode_enabled);
        }
        if (data.manual_free_only !== undefined) {
          setManualFreeOnly(data.manual_free_only);
        }
        if (data.paid_spend_cap_usd !== undefined) {
          setPaidSpendCap(data.paid_spend_cap_usd);
          setBudgetInput(String(data.paid_spend_cap_usd));
        }
        if (data.concurrency !== undefined) {
          setConcurrency(data.concurrency);
        }
        if (data.match_threshold !== undefined) {
          setMatchThreshold(data.match_threshold);
        }
      }

      await Promise.all([loadOpenRouterModels(false), refreshUsageState()]);
    } catch (err) {
      console.error('Failed to fetch settings from backend:', err);
    } finally {
      setLoading(false);
    }
  }, [loadOpenRouterModels, refreshUsageState]);

  useEffect(() => {
    fetchSettings();
  }, [fetchSettings]);

  // Live SSE sync so budget caps, mid-batch switches, and manual free-only toggles reflect immediately
  useEffect(() => {
    const eventSource = new EventSource(collectionService.getLogStreamUrl());
    eventSource.onmessage = (event) => {
      try {
        const parsed = JSON.parse(event.data) as LogEventItem;
        const src = (parsed?.source || '').toUpperCase();
        const msg = (parsed?.message || '').toLowerCase();
        if (
          src === 'AI_MATCHER' &&
          (msg.includes('spend cap') ||
            msg.includes('manual budget unlock') ||
            msg.includes('free-only') ||
            msg.includes('budget') ||
            msg.includes('updated ai matching settings') ||
            msg.includes('switching') ||
            msg.includes('finished'))
        ) {
          void refreshUsageState();
        }
      } catch {
        // Ignore heartbeat frames
      }
    };

    const handleFocus = () => {
      void refreshUsageState();
    };
    window.addEventListener('focus', handleFocus);

    return () => {
      eventSource.close();
      window.removeEventListener('focus', handleFocus);
    };
  }, [refreshUsageState]);

  const autoSaveSettings = useCallback(
    async (
      keyToSave: string,
      modelToSave: string,
      concurrencyToSave: number,
      thresholdToSave: number,
      hybridToSave: boolean
    ): Promise<boolean> => {
      if (saveTimeoutRef.current) {
        clearTimeout(saveTimeoutRef.current);
        saveTimeoutRef.current = null;
      }
      setSaving(true);
      try {
        const keyTrimmed = keyToSave.trim();
        const payload: MatchingSettingsUpdatePayload = {
          selected_model: modelToSave,
          hybrid_mode_enabled: hybridToSave,
          concurrency: hybridToSave ? HYBRID_LOCKED_CONCURRENCY : concurrencyToSave,
          match_threshold: thresholdToSave,
        };
        if (keyTrimmed) {
          payload.openrouter_api_key = keyTrimmed;
        }

        const res = await matchingService.updateSettings(payload);

        if (res) {
          setHasApiKey(res.has_api_key);
          setMaskedKey(res.masked_api_key);
          if (res.selected_model) {
            setSelectedModel(res.selected_model);
          }
          if (res.is_model_available !== undefined) {
            setIsModelAvailable(res.is_model_available);
          }
          if (res.hybrid_mode_enabled !== undefined) {
            setHybridModeEnabled(res.hybrid_mode_enabled);
          }
          if (res.manual_free_only !== undefined) {
            setManualFreeOnly(res.manual_free_only);
          }
          if (res.paid_spend_cap_usd !== undefined) {
            setPaidSpendCap(res.paid_spend_cap_usd);
            setBudgetInput(String(res.paid_spend_cap_usd));
          }
          if (res.concurrency !== undefined) {
            setConcurrency(res.concurrency);
          }
          if (res.match_threshold !== undefined) {
            setMatchThreshold(res.match_threshold);
          }
          if (keyTrimmed) {
            setOpenRouterKey('');
            setIsEditingKey(false);
            void refreshUsageState();
          }
        }
        return true;
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : 'Failed to save settings';
        setFeedback({ message: msg, severity: 'error' });
        return false;
      } finally {
        setSaving(false);
      }
    },
    [refreshUsageState]
  );

  const debouncedSave = useCallback(
    (
      keyToSave: string,
      modelToSave: string,
      concurrencyToSave: number,
      thresholdToSave: number,
      hybridToSave: boolean
    ) => {
      if (saveTimeoutRef.current) {
        clearTimeout(saveTimeoutRef.current);
      }
      saveTimeoutRef.current = setTimeout(() => {
        void autoSaveSettings(
          keyToSave,
          modelToSave,
          concurrencyToSave,
          thresholdToSave,
          hybridToSave
        );
      }, 1000);
    },
    [autoSaveSettings]
  );

  const handleKeyChange = (val: string) => {
    setOpenRouterKey(val);
    debouncedSave(val, selectedModel, concurrency, matchThreshold, hybridModeEnabled);
  };

  const handleSaveKey = async () => {
    if (!openRouterKey.trim()) return;
    const ok = await autoSaveSettings(
      openRouterKey,
      selectedModel,
      concurrency,
      matchThreshold,
      hybridModeEnabled
    );
    if (ok) {
      setIsEditingKey(false);
      setFeedback({ message: 'OpenRouter API key updated successfully', severity: 'success' });
      void refreshUsageState();
    }
  };

  const handleCancelEditKey = () => {
    setOpenRouterKey('');
    setIsEditingKey(false);
  };

  const handleDeleteKey = async () => {
    try {
      setSaving(true);
      const res = await matchingService.deleteApiKey();
      if (res) {
        setHasApiKey(res.has_api_key);
        setMaskedKey(res.masked_api_key);
      } else {
        setHasApiKey(false);
        setMaskedKey('');
      }
      setOpenRouterKey('');
      setIsEditingKey(true);
      setFeedback({
        message: 'OpenRouter API key deleted. Please enter a new key.',
        severity: 'success',
      });
      void refreshUsageState();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to delete API key';
      setFeedback({ message: msg, severity: 'error' });
    } finally {
      setSaving(false);
    }
  };

  const handleUnlockBudget = async () => {
    setUnlockingBudget(true);
    try {
      const updated = await matchingService.unlockBudgetCycle();
      setUsageState(updated);
      const cap = updated.paid_spend_cap_usd ?? paidSpendCap;
      setFeedback({
        message: `New $${cap.toFixed(2)} paid budget cycle unlocked. Paid routing resumed.`,
        severity: 'success',
      });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to unlock new budget cycle';
      setFeedback({ message: msg, severity: 'error' });
    } finally {
      setUnlockingBudget(false);
    }
  };

  const handleToggleManualFreeOnly = async (nextFreeOnly: boolean) => {
    const prev = manualFreeOnly;
    setTogglingFreeOnly(true);
    setManualFreeOnly(nextFreeOnly);
    try {
      const updated = await matchingService.toggleManualFreeOnly(nextFreeOnly);
      setUsageState(updated);
      setManualFreeOnly(Boolean(updated.manual_free_only));
      setFeedback({
        message: nextFreeOnly
          ? 'Free Models Only enabled — paid models stopped. Evaluations use :free models (max 3 workers) with jittered retry backoff.'
          : 'Free Models Only disabled — saved paid model & concurrency routing restored.',
        severity: 'success',
      });
    } catch (err: unknown) {
      setManualFreeOnly(prev);
      const msg = err instanceof Error ? err.message : 'Failed to update Free Models Only mode';
      setFeedback({ message: msg, severity: 'error' });
    } finally {
      setTogglingFreeOnly(false);
    }
  };

  const handleSaveSpendCap = async (nextCapRaw: number) => {
    const clamped = clampSpendCap(nextCapRaw);
    setSaving(true);
    try {
      const res = await matchingService.updateSettings({ paid_spend_cap_usd: clamped });
      const savedCap = res.paid_spend_cap_usd ?? clamped;
      setPaidSpendCap(savedCap);
      setBudgetInput(String(savedCap));
      await refreshUsageState();
      setFeedback({
        message: `Paid spend cycle budget set to $${savedCap.toFixed(2)}. Evaluations automatically switch to :free models after $${savedCap.toFixed(2)}.`,
        severity: 'success',
      });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to update paid spend cap';
      setFeedback({ message: msg, severity: 'error' });
    } finally {
      setSaving(false);
    }
  };

  const handleModelChange = (modelId: string) => {
    if (!modelId) return;
    const picked = availableModels.find((m) => m.id === modelId);
    if (hybridModeEnabled && isFreeModelId(modelId, picked)) {
      setFeedback({
        message:
          'Disable Hybrid Mode before picking a :free model. Hybrid Mode already uses free models first and needs a Paid fallback model.',
        severity: 'warning',
      });
      return;
    }
    setSelectedModel(modelId);
    debouncedSave(openRouterKey, modelId, concurrency, matchThreshold, hybridModeEnabled);
    const modelName = picked?.name || modelId;
    setFeedback({ message: `Active model set to ${modelName}`, severity: 'success' });
  };

  const handleToggleHybrid = async (nextHybrid: boolean) => {
    if (nextHybrid && isFreeModelId(selectedModel, currentModelObj)) {
      setFeedback({
        message:
          'Select a Paid model above first before enabling Hybrid Mode (used when OpenRouter :free models hit rate limits).',
        severity: 'warning',
      });
      return;
    }
    const prevHybrid = hybridModeEnabled;
    const prevConcurrency = concurrency;
    const nextConcurrency = nextHybrid ? HYBRID_LOCKED_CONCURRENCY : concurrency;

    setHybridModeEnabled(nextHybrid);
    if (nextHybrid) {
      setConcurrency(HYBRID_LOCKED_CONCURRENCY);
    }

    const ok = await autoSaveSettings(
      openRouterKey,
      selectedModel,
      nextConcurrency,
      matchThreshold,
      nextHybrid
    );
    if (!ok) {
      setHybridModeEnabled(prevHybrid);
      setConcurrency(prevConcurrency);
      return;
    }
    setFeedback({
      message: nextHybrid
        ? 'Hybrid Mode enabled: rotating up to 3 :free models first (20 RPM), concurrency locked to 3.'
        : 'Hybrid Mode disabled: using direct selected model and custom concurrency.',
      severity: 'info',
    });
  };

  const updateThreshold = (newVal: number) => {
    const clamped = Math.min(95, Math.max(50, newVal));
    setMatchThreshold(clamped);
    debouncedSave(openRouterKey, selectedModel, concurrency, clamped, hybridModeEnabled);
  };

  const updateConcurrency = (newVal: number) => {
    if (hybridModeEnabled) {
      setFeedback({
        message:
          'Concurrency is locked to 3 workers while Hybrid Mode is active to avoid :free 20 RPM rate limits. Disable Hybrid Mode first to adjust workers.',
        severity: 'warning',
      });
      return;
    }
    const clamped = Math.min(50, Math.max(1, newVal));
    setConcurrency(clamped);
    debouncedSave(openRouterKey, selectedModel, clamped, matchThreshold, false);
  };

  const handleTestConnection = async () => {
    setTesting(true);
    try {
      const res = await matchingService.testConnection(
        openRouterKey.trim() || undefined
      );

      if (res.valid) {
        setFeedback({
          message: res.message || 'OpenRouter connection successful!',
          severity: 'success',
        });
        loadOpenRouterModels(true);
      } else {
        setFeedback({
          message: res.message || 'OpenRouter connection failed',
          severity: 'error',
        });
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Connection test failed';
      setFeedback({ message: msg, severity: 'error' });
    } finally {
      setTesting(false);
    }
  };

  const currentModelObj = useMemo(() => {
    return availableModels.find((m) => m.id === selectedModel);
  }, [selectedModel, availableModels]);

  const liveFreePreview = useMemo(() => {
    const freeIds = availableModels
      .filter((m) => isFreeModelId(m.id, m) && m.id !== 'openrouter/free')
      .map((m) => m.id);
    const top = freeIds.slice(0, 3);
    top.push('openrouter/free');
    return { top, totalLive: freeIds.length };
  }, [availableModels]);

  const showNoCacheWarning = useMemo(() => {
    if (loading || loadingModels || !currentModelObj) return false;
    return !isFreeModelId(selectedModel, currentModelObj) && currentModelObj.supportsCaching === false;
  }, [loading, loadingModels, currentModelObj, selectedModel]);

  const isModelDecommissioned = useMemo(() => {
    if (loadingModels || loading) return false;
    if (isModelAvailable === false) return true;
    if (availableModels.length > POPULAR_FALLBACK_MODELS.length) {
      return !availableModels.some((m) => m.id === selectedModel);
    }
    return false;
  }, [loadingModels, loading, isModelAvailable, availableModels, selectedModel]);

  const spendCapUsd = usageState?.paid_spend_cap_usd ?? paidSpendCap;
  const cycleSpendUsd = usageState?.cycle_spend_usd ?? 0;
  const cycleProgressPct = spendCapUsd > 0 ? Math.min(100, Math.round((cycleSpendUsd / spendCapUsd) * 100)) : 0;
  const freeOnlyLocked = Boolean(usageState?.free_only_locked) || manualFreeOnly;
  const spendCapLocked = usageState?.spend_cap_locked ?? (Boolean(usageState?.free_only_locked) && !manualFreeOnly);
  const runtimeCappedByFreeLock =
    freeOnlyLocked && !hybridModeEnabled && concurrency > FREE_ONLY_MAX_CONCURRENCY;

  const modelFilter = useMemo(
    () =>
      createFilterOptions<ModelOption>({
        stringify: (option) => `${option.name} ${option.id} ${option.provider}`,
        limit: 100,
      }),
    []
  );

  useEffect(() => {
    return () => {
      if (saveTimeoutRef.current) {
        clearTimeout(saveTimeoutRef.current);
      }
    };
  }, []);

  if (loading) {
    return (
      <AppLayout>
        <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '60vh' }}>
          <CircularProgress size={32} sx={{ color: ACCENT }} />
        </Box>
      </AppLayout>
    );
  }

  return (
    <AppLayout>
      <Box sx={{ maxWidth: 840, mx: 'auto', p: { xs: 2.5, md: 4 } }}>
        <SectionHeader
          title="SETTINGS"
          subtitle="Configure tactical AI matching engine, OpenRouter credentials, budget limits, and model routing"
        />

        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
          {/* Card 1: OpenRouter API Key */}
          <SettingCard>
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1.5 }}>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
                <VpnKeyIcon sx={{ color: ACCENT, fontSize: 20 }} />
                <Typography
                  sx={{
                    fontFamily: "'Chakra Petch', sans-serif",
                    fontWeight: 700,
                    fontSize: '1rem',
                    color: TEXT,
                  }}
                >
                  OPENROUTER API KEY
                </Typography>
              </Box>

              <StatusBadge
                active={hasApiKey}
                label={hasApiKey ? 'CONFIGURED' : 'REQUIRED'}
              />
            </Box>

            <Typography sx={{ color: TEXT_SEC, fontSize: '0.8rem', mb: 2, lineHeight: 1.5 }}>
              Enter your personal OpenRouter API key to enable tactical evaluation (match score, rationale,
              salary brackets, and interview rounds).
            </Typography>

            {hasApiKey && !isEditingKey ? (
              <Box
                sx={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  p: 1.5,
                  px: 2,
                  backgroundColor: '#0A0A0A',
                  border: '1px solid rgba(255, 255, 255, 0.08)',
                  borderRadius: 1,
                  gap: 2,
                }}
              >
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, minWidth: 0 }}>
                  <VpnKeyIcon sx={{ color: '#22C55E', fontSize: 18, flexShrink: 0 }} />
                  <Typography
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.85rem',
                      color: '#22C55E',
                      letterSpacing: '0.05em',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                    }}
                  >
                    {maskedKey}
                  </Typography>
                </Box>

                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexShrink: 0 }}>
                  <Button
                    size="small"
                    variant="outlined"
                    onClick={handleTestConnection}
                    disabled={testing}
                    startIcon={testing ? <CircularProgress size={12} sx={{ color: '#fff' }} /> : <NetworkCheckIcon sx={{ fontSize: 14 }} />}
                    sx={{
                      fontFamily: "'JetBrains Mono'",
                      fontSize: '0.72rem',
                      fontWeight: 700,
                      px: 1.5,
                      py: 0.5,
                      borderColor: 'rgba(255, 255, 255, 0.15)',
                      color: TEXT,
                      '&:hover': { borderColor: ACCENT, backgroundColor: 'rgba(255, 77, 0, 0.06)' },
                    }}
                  >
                    {testing ? 'TESTING...' : 'TEST'}
                  </Button>

                  <Button
                    size="small"
                    variant="outlined"
                    onClick={() => setIsEditingKey(true)}
                    startIcon={<EditIcon sx={{ fontSize: 14 }} />}
                    sx={{
                      fontFamily: "'JetBrains Mono'",
                      fontSize: '0.72rem',
                      fontWeight: 700,
                      px: 1.5,
                      py: 0.5,
                      borderColor: 'rgba(255, 255, 255, 0.15)',
                      color: TEXT,
                      '&:hover': { borderColor: ACCENT, backgroundColor: 'rgba(255, 77, 0, 0.06)' },
                    }}
                  >
                    EDIT
                  </Button>

                  <Button
                    size="small"
                    variant="outlined"
                    onClick={handleDeleteKey}
                    disabled={saving}
                    startIcon={<DeleteOutlineIcon sx={{ fontSize: 14 }} />}
                    sx={{
                      fontFamily: "'JetBrains Mono'",
                      fontSize: '0.72rem',
                      fontWeight: 700,
                      px: 1.5,
                      py: 0.5,
                      borderColor: 'rgba(239, 68, 68, 0.3)',
                      color: '#EF4444',
                      '&:hover': {
                        borderColor: '#EF4444',
                        backgroundColor: 'rgba(239, 68, 68, 0.08)',
                      },
                    }}
                  >
                    DELETE
                  </Button>
                </Box>
              </Box>
            ) : (
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                <TextField
                  fullWidth
                  size="small"
                  type={showKey ? 'text' : 'password'}
                  value={openRouterKey}
                  onChange={(e) => handleKeyChange(e.target.value)}
                  placeholder="sk-or-v1-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
                  InputProps={{
                    startAdornment: (
                      <InputAdornment position="start">
                        <VpnKeyIcon sx={{ color: TEXT_MUTE, fontSize: 18 }} />
                      </InputAdornment>
                    ),
                    endAdornment: (
                      <InputAdornment position="end">
                        <IconButton
                          size="small"
                          onClick={() => setShowKey(!showKey)}
                          edge="end"
                          sx={{ color: TEXT_SEC, '&:hover': { color: ACCENT } }}
                        >
                          {showKey ? <VisibilityOffIcon sx={{ fontSize: 18 }} /> : <VisibilityIcon sx={{ fontSize: 18 }} />}
                        </IconButton>
                      </InputAdornment>
                    ),
                  }}
                  sx={{
                    '& .MuiOutlinedInput-root': {
                      backgroundColor: '#0A0A0A',
                      borderRadius: 1,
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.85rem',
                      color: TEXT,
                      '& fieldset': { borderColor: 'rgba(255,255,255,0.08)' },
                      '&:hover fieldset': { borderColor: 'rgba(255,255,255,0.2)' },
                      '&.Mui-focused fieldset': { borderColor: ACCENT },
                    },
                    '& input::placeholder': { color: TEXT_MUTE, opacity: 1 },
                  }}
                />

                <Box sx={{ display: 'flex', justifyContent: 'flex-end', gap: 1 }}>
                  {hasApiKey && (
                    <Button
                      size="small"
                      variant="outlined"
                      onClick={handleCancelEditKey}
                      startIcon={<CloseIcon sx={{ fontSize: 14 }} />}
                      sx={{
                        fontFamily: "'JetBrains Mono'",
                        fontSize: '0.75rem',
                        color: TEXT_SEC,
                        borderColor: 'rgba(255, 255, 255, 0.1)',
                        '&:hover': { borderColor: 'rgba(255, 255, 255, 0.25)' },
                      }}
                    >
                      CANCEL
                    </Button>
                  )}
                  <Button
                    size="small"
                    variant="contained"
                    onClick={handleSaveKey}
                    disabled={!openRouterKey.trim() || saving}
                    startIcon={<CheckIcon sx={{ fontSize: 14 }} />}
                    sx={{
                      fontFamily: "'JetBrains Mono'",
                      fontSize: '0.75rem',
                      fontWeight: 700,
                      backgroundColor: ACCENT,
                      color: '#fff',
                      '&:hover': { backgroundColor: '#e04300' },
                    }}
                  >
                    SAVE KEY
                  </Button>
                </Box>
              </Box>
            )}
          </SettingCard>

          {/* Card 2: AI Budget Safety, Free-Only Lock & Model Selection */}
          <SettingCard>
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
                <PsychologyIcon sx={{ color: ACCENT, fontSize: 20 }} />
                <Typography
                  sx={{
                    fontFamily: "'Chakra Petch', sans-serif",
                    fontWeight: 700,
                    fontSize: '1rem',
                    color: TEXT,
                  }}
                >
                  {hybridModeEnabled ? 'PAID FALLBACK MODEL' : 'SELECT YOUR MODEL'}
                </Typography>
              </Box>

              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <Typography
                  sx={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.7rem',
                    color: TEXT_SEC,
                  }}
                >
                  {availableModels.length} text models
                </Typography>
                <IconButton
                  size="small"
                  onClick={() => loadOpenRouterModels(true)}
                  disabled={loadingModels}
                  sx={{ color: TEXT_SEC, '&:hover': { color: ACCENT } }}
                >
                  {loadingModels ? (
                    <CircularProgress size={14} sx={{ color: ACCENT }} />
                  ) : (
                    <RefreshIcon sx={{ fontSize: 16 }} />
                  )}
                </IconButton>
              </Box>
            </Box>

            {/* Always-Visible AI Budget & Free-Only Guard Panel */}
            <Box
              sx={{
                p: 2,
                mb: 2.5,
                backgroundColor: '#0A0A0D',
                border: `1px solid ${
                  spendCapLocked
                    ? 'rgba(245, 158, 11, 0.35)'
                    : manualFreeOnly
                      ? 'rgba(34, 197, 94, 0.35)'
                      : 'rgba(255, 255, 255, 0.08)'
                }`,
                borderRadius: 1.5,
                display: 'flex',
                flexDirection: 'column',
                gap: 2,
              }}
            >
              {/* Guard Header + Cycle Spend Progress */}
              <Box>
                <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 1, mb: 0.75 }}>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    <ShieldRoundedIcon
                      sx={{
                        fontSize: 18,
                        color: spendCapLocked ? '#F59E0B' : manualFreeOnly ? '#22C55E' : '#38BDF8',
                      }}
                    />
                    <Typography
                      sx={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: '0.74rem',
                        fontWeight: 800,
                        letterSpacing: '0.07em',
                        color: TEXT,
                      }}
                    >
                      AI BUDGET & FREE-ONLY GUARD
                    </Typography>
                  </Box>
                  <Typography
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.62rem',
                      fontWeight: 800,
                      px: 1,
                      py: 0.25,
                      borderRadius: 0.5,
                      color: spendCapLocked ? '#FBBF24' : manualFreeOnly ? '#22C55E' : '#38BDF8',
                      backgroundColor: spendCapLocked
                        ? 'rgba(245, 158, 11, 0.14)'
                        : manualFreeOnly
                          ? 'rgba(34, 197, 94, 0.14)'
                          : 'rgba(56, 189, 248, 0.12)',
                      border: `1px solid ${
                        spendCapLocked
                          ? 'rgba(245, 158, 11, 0.35)'
                          : manualFreeOnly
                            ? 'rgba(34, 197, 94, 0.35)'
                            : 'rgba(56, 189, 248, 0.3)'
                      }`,
                    }}
                  >
                    {spendCapLocked
                      ? `CAP LOCKED · :FREE ONLY`
                      : manualFreeOnly
                        ? 'FREE MODELS ONLY (MANUAL)'
                        : `BUDGET ACTIVE · $${spendCapUsd.toFixed(2)} CAP`}
                  </Typography>
                </Box>

                <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 0.6 }}>
                  <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.68rem', color: TEXT_SEC }}>
                    Cycle Paid Spend: <strong style={{ color: '#fff' }}>${cycleSpendUsd.toFixed(4)}</strong> / ${spendCapUsd.toFixed(2)}
                  </Typography>
                  <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.66rem', color: spendCapLocked ? '#FBBF24' : '#94A3B8' }}>
                    {spendCapLocked
                      ? 'Cap reached — paid routing blocked'
                      : `$${Math.max(0, spendCapUsd - cycleSpendUsd).toFixed(2)} left in cycle`}
                  </Typography>
                </Box>

                <Box sx={{ height: 5, borderRadius: 999, overflow: 'hidden', backgroundColor: '#18181B' }}>
                  <Box
                    sx={{
                      width: `${cycleProgressPct}%`,
                      height: '100%',
                      backgroundColor: spendCapLocked ? '#F59E0B' : manualFreeOnly ? '#22C55E' : '#38BDF8',
                      transition: 'width 0.3s ease',
                    }}
                  />
                </Box>
              </Box>

              {/* Row 1: Manual "Free Models Only" Switch */}
              <Box
                sx={{
                  p: 1.5,
                  borderRadius: 1,
                  backgroundColor: manualFreeOnly ? 'rgba(34, 197, 94, 0.06)' : '#121215',
                  border: `1px solid ${manualFreeOnly ? 'rgba(34, 197, 94, 0.3)' : 'rgba(255,255,255,0.06)'}`,
                  display: 'flex',
                  alignItems: { xs: 'flex-start', sm: 'center' },
                  justifyContent: 'space-between',
                  flexDirection: { xs: 'column', sm: 'row' },
                  gap: 1.5,
                }}
              >
                <Box sx={{ flex: 1 }}>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.85, mb: 0.35 }}>
                    {manualFreeOnly ? (
                      <PauseCircleOutlineRoundedIcon sx={{ fontSize: 16, color: '#22C55E' }} />
                    ) : (
                      <PlayCircleOutlineRoundedIcon sx={{ fontSize: 16, color: TEXT_SEC }} />
                    )}
                    <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.72rem', fontWeight: 800, color: TEXT }}>
                      FREE MODELS ONLY (STOP PAID MODELS)
                    </Typography>
                  </Box>
                  <Typography sx={{ fontSize: '0.72rem', color: TEXT_SEC, lineHeight: 1.45 }}>
                    Stops all paid model calls immediately (even mid-batch) and runs only <strong style={{ color: '#22C55E' }}>:free</strong> models
                    (max {FREE_ONLY_MAX_CONCURRENCY} workers) with automatic jittered retry backoff on rate limits. Your paid model &amp; worker settings remain saved underneath.
                  </Typography>
                </Box>

                <Switch
                  checked={manualFreeOnly}
                  disabled={togglingFreeOnly}
                  onChange={(e) => void handleToggleManualFreeOnly(e.target.checked)}
                  sx={{
                    flexShrink: 0,
                    '& .MuiSwitch-switchBase.Mui-checked': { color: '#22C55E' },
                    '& .MuiSwitch-switchBase.Mui-checked + .MuiSwitch-track': {
                      backgroundColor: '#22C55E',
                    },
                  }}
                />
              </Box>

              {/* Row 2: Configurable Paid Spend Cycle Budget */}
              <Box
                sx={{
                  p: 1.5,
                  borderRadius: 1,
                  backgroundColor: '#121215',
                  border: '1px solid rgba(255, 255, 255, 0.06)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 1.15,
                }}
              >
                <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 1 }}>
                  <Box>
                    <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.7rem', fontWeight: 800, color: TEXT }}>
                      PAID SPEND CYCLE BUDGET CAP (USD)
                    </Typography>
                    <Typography sx={{ fontSize: '0.7rem', color: TEXT_SEC }}>
                      Once cycle spend hits this cap, evaluations lock to <strong style={{ color: '#22C55E' }}>:free</strong> models only (min ${MIN_SPEND_CAP_USD.toFixed(2)} · max ${MAX_SPEND_CAP_USD}).
                    </Typography>
                  </Box>
                </Box>

                <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 1 }}>
                  {SPEND_CAP_PRESETS.map((preset) => {
                    const active = Math.abs(spendCapUsd - preset) < 0.005;
                    return (
                      <Button
                        key={preset}
                        size="small"
                        disabled={saving}
                        onClick={() => void handleSaveSpendCap(preset)}
                        sx={{
                          minWidth: 52,
                          py: 0.45,
                          px: 1.1,
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: '0.7rem',
                          fontWeight: active ? 800 : 600,
                          color: active ? '#fff' : TEXT_SEC,
                          backgroundColor: active ? 'rgba(56, 189, 248, 0.2)' : 'rgba(255, 255, 255, 0.03)',
                          border: `1px solid ${active ? '#38BDF8' : 'rgba(255, 255, 255, 0.08)'}`,
                          borderRadius: 0.75,
                          '&:hover': {
                            borderColor: '#38BDF8',
                            backgroundColor: 'rgba(56, 189, 248, 0.12)',
                          },
                        }}
                      >
                        ${preset}
                      </Button>
                    );
                  })}

                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, ml: { xs: 0, sm: 'auto' } }}>
                    <TextField
                      size="small"
                      type="number"
                      value={budgetInput}
                      onChange={(e) => setBudgetInput(e.target.value)}
                      inputProps={{ min: MIN_SPEND_CAP_USD, max: MAX_SPEND_CAP_USD, step: 0.5 }}
                      InputProps={{
                        startAdornment: (
                          <InputAdornment position="start">
                            <Typography sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.75rem', color: TEXT_SEC }}>
                              $
                            </Typography>
                          </InputAdornment>
                        ),
                      }}
                      sx={{
                        width: 108,
                        '& .MuiOutlinedInput-root': {
                          height: 32,
                          backgroundColor: '#0A0A0A',
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: '0.76rem',
                          color: TEXT,
                          '& fieldset': { borderColor: 'rgba(255,255,255,0.12)' },
                          '&:hover fieldset': { borderColor: '#38BDF8' },
                          '&.Mui-focused fieldset': { borderColor: '#38BDF8' },
                        },
                      }}
                    />
                    <Button
                      size="small"
                      variant="outlined"
                      disabled={saving}
                      onClick={() => void handleSaveSpendCap(parseFloat(budgetInput))}
                      sx={{
                        height: 32,
                        px: 1.4,
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: '0.68rem',
                        fontWeight: 800,
                        color: '#38BDF8',
                        borderColor: 'rgba(56, 189, 248, 0.4)',
                        backgroundColor: 'rgba(56, 189, 248, 0.08)',
                        '&:hover': {
                          borderColor: '#38BDF8',
                          backgroundColor: 'rgba(56, 189, 248, 0.18)',
                        },
                      }}
                    >
                      SET BUDGET
                    </Button>
                  </Box>
                </Box>
              </Box>
            </Box>

            {/* Spend Cap Locked Banner */}
            {spendCapLocked && (
              <Alert
                severity="warning"
                icon={<LockOutlinedIcon sx={{ color: '#F59E0B', fontSize: 19 }} />}
                sx={{
                  mb: 2.5,
                  backgroundColor: 'rgba(245, 158, 11, 0.1)',
                  border: '1px solid rgba(245, 158, 11, 0.35)',
                  color: '#FDE68A',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.74rem',
                  borderRadius: 1,
                  '& .MuiAlert-message': { width: '100%' },
                }}
              >
                <Box
                  sx={{
                    display: 'flex',
                    flexDirection: { xs: 'column', sm: 'row' },
                    alignItems: { xs: 'flex-start', sm: 'center' },
                    justifyContent: 'space-between',
                    gap: 1.5,
                  }}
                >
                  <Box>
                    <Typography sx={{ fontWeight: 800, fontSize: '0.8rem', color: '#FBBF24', mb: 0.3 }}>
                      ${spendCapUsd.toFixed(2)} PAID SPEND CAP ACTIVE (:FREE MODE LOCKED)
                    </Typography>
                    <Typography sx={{ fontSize: '0.72rem', color: '#FDE68A', lineHeight: 1.45 }}>
                      Cycle spend reached <strong style={{ color: '#fff' }}>${cycleSpendUsd.toFixed(4)}</strong> / ${spendCapUsd.toFixed(2)}.
                      Paid models are locked out and evaluations use OpenRouter <strong style={{ color: '#22C55E' }}>:free</strong> models
                      (max {FREE_ONLY_MAX_CONCURRENCY} workers) with jittered retry. Stays locked across top-ups until you manually unlock a fresh cycle.
                    </Typography>
                  </Box>
                  <Button
                    size="small"
                    variant="contained"
                    disabled={unlockingBudget}
                    onClick={() => void handleUnlockBudget()}
                    startIcon={
                      unlockingBudget ? (
                        <CircularProgress size={12} sx={{ color: '#050505' }} />
                      ) : (
                        <LockOpenRoundedIcon sx={{ fontSize: 15 }} />
                      )
                    }
                    sx={{
                      flexShrink: 0,
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.7rem',
                      fontWeight: 800,
                      backgroundColor: '#F59E0B',
                      color: '#050505',
                      px: 1.5,
                      py: 0.75,
                      '&:hover': { backgroundColor: '#FBBF24' },
                    }}
                  >
                    {unlockingBudget ? 'UNLOCKING...' : `UNLOCK NEW $${spendCapUsd} BUDGET`}
                  </Button>
                </Box>
              </Alert>
            )}

            {/* Manual Free-Only Active Banner */}
            {manualFreeOnly && !spendCapLocked && (
              <Alert
                severity="success"
                icon={<PauseCircleOutlineRoundedIcon sx={{ color: '#22C55E', fontSize: 19 }} />}
                sx={{
                  mb: 2.5,
                  backgroundColor: 'rgba(34, 197, 94, 0.08)',
                  border: '1px solid rgba(34, 197, 94, 0.35)',
                  color: '#BBF7D0',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.74rem',
                  borderRadius: 1,
                  '& .MuiAlert-message': { width: '100%' },
                }}
              >
                <Box
                  sx={{
                    display: 'flex',
                    flexDirection: { xs: 'column', sm: 'row' },
                    alignItems: { xs: 'flex-start', sm: 'center' },
                    justifyContent: 'space-between',
                    gap: 1.5,
                  }}
                >
                  <Box>
                    <Typography sx={{ fontWeight: 800, fontSize: '0.8rem', color: '#22C55E', mb: 0.3 }}>
                      MANUAL FREE-ONLY MODE ACTIVE (PAID MODELS PAUSED)
                    </Typography>
                    <Typography sx={{ fontSize: '0.72rem', color: '#BBF7D0', lineHeight: 1.45 }}>
                      Evaluations strictly route to OpenRouter <strong style={{ color: '#fff' }}>:free</strong> models (max {FREE_ONLY_MAX_CONCURRENCY} workers) with automatic jittered backoff retries on 429 limits. Your saved model ({selectedModel}) stays ready below.
                    </Typography>
                  </Box>
                  <Button
                    size="small"
                    variant="outlined"
                    disabled={togglingFreeOnly}
                    onClick={() => void handleToggleManualFreeOnly(false)}
                    startIcon={<PlayCircleOutlineRoundedIcon sx={{ fontSize: 15 }} />}
                    sx={{
                      flexShrink: 0,
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.7rem',
                      fontWeight: 800,
                      color: '#22C55E',
                      borderColor: 'rgba(34, 197, 94, 0.45)',
                      backgroundColor: 'rgba(34, 197, 94, 0.12)',
                      px: 1.5,
                      py: 0.7,
                      '&:hover': {
                        borderColor: '#22C55E',
                        backgroundColor: 'rgba(34, 197, 94, 0.22)',
                      },
                    }}
                  >
                    RESUME PAID MODELS
                  </Button>
                </Box>
              </Alert>
            )}

            {/* Decommissioned / Missing Model Warning Banner */}
            {isModelDecommissioned && (
              <Alert
                severity="error"
                icon={<WarningAmberIcon sx={{ color: '#EF4444' }} />}
                sx={{
                  mb: 2.5,
                  backgroundColor: 'rgba(239, 68, 68, 0.1)',
                  border: '1px solid rgba(239, 68, 68, 0.35)',
                  color: '#FCA5A5',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.78rem',
                  borderRadius: 1,
                  '& .MuiAlert-message': { width: '100%' },
                }}
              >
                <Typography sx={{ fontWeight: 800, fontSize: '0.82rem', color: '#EF4444', mb: 0.3 }}>
                  MODEL DECOMMISSIONED OR UNAVAILABLE
                </Typography>
                Selected model <strong style={{ color: '#fff' }}>{selectedModel}</strong> is no longer available on OpenRouter. Evaluation is halted gracefully until an active model is selected. Please pick a replacement model below.
              </Alert>
            )}

            {/* Model Search Input */}
            <Box sx={{ mb: 2.5 }}>
              <Autocomplete
                freeSolo
                size="small"
                options={availableModels}
                filterOptions={modelFilter}
                getOptionLabel={(option) => {
                  if (typeof option === 'string') return option;
                  return `${option.name} (${option.id})`;
                }}
                value={null}
                inputValue={searchInputValue}
                onInputChange={(_, newInputValue, reason) => {
                  if (reason === 'input') {
                    setSearchInputValue(newInputValue);
                  } else if (reason === 'reset' || reason === 'clear') {
                    setSearchInputValue('');
                  }
                }}
                onChange={(_, newValue) => {
                  if (!newValue) return;
                  if (typeof newValue === 'string') {
                    handleModelChange(newValue);
                  } else if (newValue.id) {
                    handleModelChange(newValue.id);
                  }
                  setSearchInputValue('');
                }}
                slotProps={{
                  paper: {
                    sx: {
                      backgroundColor: '#0D0D0F',
                      border: '1px solid rgba(255, 255, 255, 0.1)',
                      borderRadius: 1,
                      color: '#fff',
                      boxShadow: '0 16px 36px rgba(0,0,0,0.85)',
                      maxHeight: 380,
                      '& .MuiAutocomplete-option': {
                        py: 1.2,
                        px: 1.5,
                        '&[aria-selected="true"]': {
                          backgroundColor: 'rgba(255, 77, 0, 0.15) !important',
                        },
                        '&:hover, &.Mui-focused': {
                          backgroundColor: 'rgba(255, 77, 0, 0.08) !important',
                        },
                      },
                    },
                  },
                }}
                renderOption={(props, option) => {
                  const { key, ...otherProps } = props;
                  return (
                    <Box
                      component="li"
                      key={key || option.id}
                      {...otherProps}
                      sx={{
                        display: 'flex !important',
                        flexDirection: 'column !important',
                        alignItems: 'stretch !important',
                        width: '100%',
                        gap: 0.5,
                        py: 1,
                        px: 1.5,
                        borderBottom: '1px solid rgba(255, 255, 255, 0.04)',
                      }}
                    >
                      {/* Top row: Name + Badges */}
                      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
                        <Typography sx={{ fontFamily: "'JetBrains Mono'", fontSize: '0.82rem', fontWeight: 700, color: '#fff' }}>
                          {option.name}
                        </Typography>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.8, flexShrink: 0 }}>
                          {option.supportsCaching ? (
                            <Typography
                              sx={{
                                fontFamily: "'JetBrains Mono'",
                                fontSize: '0.6rem',
                                fontWeight: 800,
                                color: '#2DD4BF',
                                backgroundColor: 'rgba(45, 212, 191, 0.14)',
                                px: 0.75,
                                py: 0.2,
                                borderRadius: 0.5,
                                border: '1px solid rgba(45, 212, 191, 0.3)',
                              }}
                            >
                              KV CACHE
                            </Typography>
                          ) : !option.isFree ? (
                            <Typography
                              sx={{
                                fontFamily: "'JetBrains Mono'",
                                fontSize: '0.6rem',
                                fontWeight: 800,
                                color: '#F59E0B',
                                backgroundColor: 'rgba(245, 158, 11, 0.12)',
                                px: 0.75,
                                py: 0.2,
                                borderRadius: 0.5,
                                border: '1px solid rgba(245, 158, 11, 0.3)',
                              }}
                            >
                              NO CACHE
                            </Typography>
                          ) : null}
                          {option.isFree && (
                            <Typography
                              sx={{
                                fontFamily: "'JetBrains Mono'",
                                fontSize: '0.62rem',
                                fontWeight: 800,
                                color: '#22C55E',
                                backgroundColor: 'rgba(34, 197, 94, 0.15)',
                                px: 0.8,
                                py: 0.2,
                                borderRadius: 0.5,
                                border: '1px solid rgba(34, 197, 94, 0.3)',
                              }}
                            >
                              FREE
                            </Typography>
                          )}
                          <Typography
                            sx={{
                              fontFamily: "'JetBrains Mono'",
                              fontSize: '0.68rem',
                              fontWeight: 600,
                              color: TEXT_SEC,
                              backgroundColor: 'rgba(255, 255, 255, 0.05)',
                              px: 0.8,
                              py: 0.2,
                              borderRadius: 0.5,
                              border: '1px solid rgba(255, 255, 255, 0.08)',
                            }}
                          >
                            {option.provider}
                          </Typography>
                        </Box>
                      </Box>

                      {/* Bottom row: Model ID + Specs & Real-Time Pricing */}
                      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
                        <Typography
                          sx={{
                            fontFamily: "'JetBrains Mono'",
                            fontSize: '0.66rem',
                            color: TEXT_MUTE,
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {option.id}
                        </Typography>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.2, flexShrink: 0 }}>
                          {option.contextLength ? (
                            <Typography sx={{ fontFamily: "'JetBrains Mono'", fontSize: '0.65rem', color: '#94A3B8' }}>
                              {Math.round(option.contextLength / 1024)}k ctx
                            </Typography>
                          ) : null}
                          <Typography
                            sx={{
                              fontFamily: "'JetBrains Mono'",
                              fontSize: '0.68rem',
                              fontWeight: 700,
                              color: option.isFree ? '#22C55E' : '#38BDF8',
                            }}
                          >
                            {option.isFree
                              ? '$0 / 1M'
                              : `In: ${formatModelPrice(option.promptPricePerM)} · Out: ${formatModelPrice(option.completionPricePerM)} / 1M`}
                          </Typography>
                        </Box>
                      </Box>
                    </Box>
                  );
                }}
                renderInput={(params) => (
                  <TextField
                    {...params}
                    placeholder={
                      hybridModeEnabled
                        ? 'Search Paid fallback model (used on :free limits)'
                        : 'Search model'
                    }
                    InputProps={{
                      ...params.InputProps,
                      endAdornment: (
                        <Box sx={{ display: 'flex', alignItems: 'center', pr: 0.5 }}>
                          <SearchIcon sx={{ color: TEXT_SEC, fontSize: 18 }} />
                          {params.InputProps.endAdornment}
                        </Box>
                      ),
                    }}
                    sx={{
                      '& .MuiOutlinedInput-root': {
                        backgroundColor: '#0A0A0A',
                        borderRadius: 1,
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: '0.85rem',
                        color: TEXT,
                        '& fieldset': { borderColor: 'rgba(255,255,255,0.08)' },
                        '&:hover fieldset': { borderColor: 'rgba(255,255,255,0.2)' },
                        '&.Mui-focused fieldset': { borderColor: ACCENT },
                      },
                      '& input::placeholder': { color: TEXT_MUTE, opacity: 1 },
                    }}
                  />
                )}
              />
            </Box>

            {/* Selected Active Model Card */}
            <Box
              sx={{
                p: 2,
                px: 2.5,
                backgroundColor: '#0A0A0A',
                border: `1px solid ${isModelDecommissioned ? '#EF4444' : ACCENT}`,
                borderRadius: 1,
                boxShadow: isModelDecommissioned
                  ? '0 0 20px rgba(239, 68, 68, 0.15)'
                  : '0 0 20px rgba(255, 77, 0, 0.08)',
                display: 'flex',
                flexDirection: { xs: 'column', sm: 'row' },
                alignItems: { xs: 'flex-start', sm: 'center' },
                justifyContent: 'space-between',
                gap: 2,
              }}
            >
              <Box sx={{ minWidth: 0, flex: 1 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 0.25 }}>
                  <Typography sx={{ fontFamily: "'JetBrains Mono'", fontWeight: 800, fontSize: '0.98rem', color: '#fff' }}>
                    {currentModelObj ? currentModelObj.name : selectedModel.split('/')[1] || selectedModel}
                  </Typography>
                  <Typography
                    sx={{
                      fontFamily: "'JetBrains Mono'",
                      fontSize: '0.62rem',
                      fontWeight: 800,
                      color: isModelDecommissioned
                        ? '#EF4444'
                        : spendCapLocked
                          ? '#FBBF24'
                          : manualFreeOnly
                            ? '#22C55E'
                            : '#22C55E',
                      backgroundColor: isModelDecommissioned
                        ? 'rgba(239, 68, 68, 0.15)'
                        : spendCapLocked
                          ? 'rgba(245, 158, 11, 0.15)'
                          : 'rgba(34, 197, 94, 0.15)',
                      px: 0.8,
                      py: 0.2,
                      borderRadius: 0.5,
                      border: `1px solid ${
                        isModelDecommissioned
                          ? 'rgba(239, 68, 68, 0.3)'
                          : spendCapLocked
                            ? 'rgba(245, 158, 11, 0.35)'
                            : 'rgba(34, 197, 94, 0.3)'
                      }`,
                    }}
                  >
                    {isModelDecommissioned
                      ? 'DECOMMISSIONED'
                      : spendCapLocked
                        ? 'CAP LOCKED (:FREE)'
                        : manualFreeOnly
                          ? 'PAUSED (:FREE ONLY)'
                          : hybridModeEnabled
                            ? 'PAID FALLBACK'
                            : 'ACTIVE'}
                  </Typography>
                  {currentModelObj?.supportsCaching ? (
                    <Typography
                      sx={{
                        fontFamily: "'JetBrains Mono'",
                        fontSize: '0.6rem',
                        fontWeight: 800,
                        color: '#2DD4BF',
                        backgroundColor: 'rgba(45, 212, 191, 0.14)',
                        px: 0.75,
                        py: 0.2,
                        borderRadius: 0.5,
                        border: '1px solid rgba(45, 212, 191, 0.3)',
                      }}
                    >
                      KV CACHE
                    </Typography>
                  ) : currentModelObj && !currentModelObj.isFree ? (
                    <Typography
                      sx={{
                        fontFamily: "'JetBrains Mono'",
                        fontSize: '0.6rem',
                        fontWeight: 800,
                        color: '#F59E0B',
                        backgroundColor: 'rgba(245, 158, 11, 0.12)',
                        px: 0.75,
                        py: 0.2,
                        borderRadius: 0.5,
                        border: '1px solid rgba(245, 158, 11, 0.3)',
                      }}
                    >
                      NO CACHE
                    </Typography>
                  ) : null}
                </Box>
                <Typography sx={{ fontFamily: "'JetBrains Mono'", fontSize: '0.72rem', color: isModelDecommissioned ? '#F87171' : '#60A5FA', wordBreak: 'break-all' }}>
                  {selectedModel}
                </Typography>
              </Box>

              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexShrink: 0 }}>
                {currentModelObj && (
                  <Box sx={{ textAlign: 'right' }}>
                    <Typography sx={{ fontFamily: "'JetBrains Mono'", fontSize: '0.68rem', color: '#94A3B8' }}>
                      {currentModelObj.contextLength ? `${Math.round(currentModelObj.contextLength / 1024)}k ctx` : ''}
                      {currentModelObj.supportsCaching && currentModelObj.cachedPricePerM !== undefined
                        ? ` · Cache: ${formatModelPrice(currentModelObj.cachedPricePerM)}/1M`
                        : ''}
                    </Typography>
                    <Typography sx={{ fontFamily: "'JetBrains Mono'", fontSize: '0.72rem', fontWeight: 700, color: currentModelObj.isFree ? '#22C55E' : '#38BDF8' }}>
                      {currentModelObj.isFree
                        ? 'Free Tier'
                        : `In: ${formatModelPrice(currentModelObj.promptPricePerM)} · Out: ${formatModelPrice(currentModelObj.completionPricePerM)} / 1M`}
                    </Typography>
                  </Box>
                )}
                <Typography
                  sx={{
                    fontFamily: "'JetBrains Mono'",
                    fontSize: '0.75rem',
                    fontWeight: 700,
                    color: TEXT,
                    backgroundColor: 'rgba(255, 255, 255, 0.06)',
                    px: 1.5,
                    py: 0.6,
                    borderRadius: 1,
                    border: '1px solid rgba(255, 255, 255, 0.12)',
                  }}
                >
                  {currentModelObj ? currentModelObj.provider : 'OpenRouter'}
                </Typography>
              </Box>
            </Box>

            {/* Heads-up banner when paid model has no KV cache support */}
            {showNoCacheWarning && (
              <Alert
                severity="warning"
                icon={<WarningAmberIcon sx={{ color: '#F59E0B', fontSize: 18 }} />}
                sx={{
                  mt: 2,
                  backgroundColor: 'rgba(245, 158, 11, 0.08)',
                  border: '1px solid rgba(245, 158, 11, 0.3)',
                  color: '#FDE68A',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.74rem',
                  borderRadius: 1,
                }}
              >
                Prompt KV Caching is not supported by this model—full resumes and system rules are billed for every job. Pick a <strong style={{ color: '#2DD4BF' }}>KV CACHE</strong> model (such as DeepSeek V3, Claude 3.5, or GPT-4o Mini) to maximize token savings.
              </Alert>
            )}
          </SettingCard>

          {/* Card 3: Matching Parameters & Hybrid Mode */}
          <SettingCard>
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
                <TuneIcon sx={{ color: ACCENT, fontSize: 20 }} />
                <Typography
                  sx={{
                    fontFamily: "'Chakra Petch', sans-serif",
                    fontWeight: 700,
                    fontSize: '1rem',
                    color: TEXT,
                  }}
                >
                  MATCHING PARAMETERS
                </Typography>
              </Box>
            </Box>

            {/* Hybrid Mode Toggle Sub-Panel */}
            <Box
              sx={{
                p: 2,
                mb: 2.5,
                backgroundColor: hybridModeEnabled ? 'rgba(45, 212, 191, 0.05)' : '#0A0A0A',
                border: `1px solid ${hybridModeEnabled ? 'rgba(45, 212, 191, 0.35)' : 'rgba(255, 255, 255, 0.08)'}`,
                borderRadius: 1.5,
                display: 'flex',
                alignItems: { xs: 'flex-start', sm: 'center' },
                justifyContent: 'space-between',
                flexDirection: { xs: 'column', sm: 'row' },
                gap: 1.5,
              }}
            >
              <Box sx={{ flex: 1 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 0.6 }}>
                  <SwapHorizIcon sx={{ fontSize: 17, color: hybridModeEnabled ? '#2DD4BF' : TEXT_SEC }} />
                  <Typography
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.74rem',
                      fontWeight: 800,
                      letterSpacing: '0.07em',
                      color: TEXT,
                    }}
                  >
                    HYBRID FREE + PAID ROUTING
                  </Typography>
                  <Typography
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.6rem',
                      fontWeight: 800,
                      px: 0.85,
                      py: 0.15,
                      borderRadius: 0.5,
                      color: hybridModeEnabled ? '#2DD4BF' : TEXT_SEC,
                      backgroundColor: hybridModeEnabled
                        ? 'rgba(45, 212, 191, 0.14)'
                        : 'rgba(255, 255, 255, 0.05)',
                      border: `1px solid ${
                        hybridModeEnabled ? 'rgba(45, 212, 191, 0.3)' : 'rgba(255, 255, 255, 0.1)'
                      }`,
                    }}
                  >
                    {hybridModeEnabled ? 'ACTIVE · 3 WORKERS LOCKED' : 'OFF · DIRECT MODEL'}
                  </Typography>
                </Box>
                <Typography sx={{ color: TEXT_SEC, fontSize: '0.74rem', lineHeight: 1.45 }}>
                  Tries up to 3 dynamic OpenRouter <strong style={{ color: '#22C55E' }}>:free</strong> models first (&le; 20 RPM, 1,000 req/day UTC rollover) and switches cleanly to your Paid fallback model on 429 congestion.
                </Typography>
                {hybridModeEnabled && (
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap', mt: 1 }}>
                    <Typography
                      sx={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: '0.6rem',
                        fontWeight: 700,
                        color: '#2DD4BF',
                      }}
                    >
                      LIVE QUEUE ({liveFreePreview.totalLive} :free):
                    </Typography>
                    {liveFreePreview.top.map((fid) => (
                      <Typography
                        key={fid}
                        component="span"
                        sx={{
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: '0.58rem',
                          color: '#22C55E',
                          backgroundColor: 'rgba(34, 197, 94, 0.1)',
                          border: '1px solid rgba(34, 197, 94, 0.25)',
                          borderRadius: 0.5,
                          px: 0.65,
                          py: 0.15,
                        }}
                      >
                        {fid}
                      </Typography>
                    ))}
                  </Box>
                )}
              </Box>

              <Switch
                checked={hybridModeEnabled}
                onChange={(e) => void handleToggleHybrid(e.target.checked)}
                disabled={saving}
                sx={{
                  flexShrink: 0,
                  '& .MuiSwitch-switchBase.Mui-checked': { color: '#2DD4BF' },
                  '& .MuiSwitch-switchBase.Mui-checked + .MuiSwitch-track': {
                    backgroundColor: '#2DD4BF',
                  },
                }}
              />
            </Box>

            <Box
              sx={{
                display: 'grid',
                gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' },
                gap: 2.5,
              }}
            >
              {/* Column 1: Fit Score Threshold */}
              <Box
                sx={{
                  p: 2.5,
                  backgroundColor: '#0A0A0A',
                  border: '1px solid rgba(255, 255, 255, 0.08)',
                  borderRadius: 1.5,
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  gap: 2,
                }}
              >
                <Box>
                  <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1 }}>
                    <Typography
                      sx={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: '0.72rem',
                        fontWeight: 700,
                        color: TEXT,
                        textTransform: 'uppercase',
                        letterSpacing: '0.08em',
                      }}
                    >
                      FIT SCORE THRESHOLD
                    </Typography>
                    <Typography
                      sx={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: '0.65rem',
                        fontWeight: 800,
                        px: 1,
                        py: 0.2,
                        borderRadius: 0.5,
                        color: matchThreshold >= 80 ? '#22C55E' : matchThreshold >= 65 ? '#60A5FA' : '#F59E0B',
                        backgroundColor: matchThreshold >= 80 ? 'rgba(34, 197, 94, 0.15)' : matchThreshold >= 65 ? 'rgba(96, 165, 250, 0.15)' : 'rgba(245, 158, 11, 0.15)',
                        border: `1px solid ${matchThreshold >= 80 ? 'rgba(34, 197, 94, 0.3)' : matchThreshold >= 65 ? 'rgba(96, 165, 250, 0.3)' : 'rgba(245, 158, 11, 0.3)'}`,
                      }}
                    >
                      {matchThreshold >= 80 ? 'STRICT' : matchThreshold >= 65 ? 'BALANCED' : 'LENIENT'}
                    </Typography>
                  </Box>
                  <Typography sx={{ color: TEXT_SEC, fontSize: '0.75rem', lineHeight: 1.4 }}>
                    Minimum score required to approve a job posting. Scores below this are marked as Rejected.
                  </Typography>
                </Box>

                {/* Tactile Stepper Box */}
                <Box
                  sx={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    backgroundColor: '#141414',
                    border: '1px solid rgba(255, 255, 255, 0.1)',
                    borderRadius: 1,
                    p: 1,
                  }}
                >
                  <IconButton
                    size="small"
                    onClick={() => updateThreshold(matchThreshold - 5)}
                    disabled={matchThreshold <= 50}
                    sx={{
                      color: TEXT,
                      backgroundColor: 'rgba(255, 255, 255, 0.05)',
                      '&:hover': { backgroundColor: 'rgba(255, 77, 0, 0.2)', color: ACCENT },
                      '&.Mui-disabled': { color: TEXT_MUTE, backgroundColor: 'transparent' },
                    }}
                  >
                    <RemoveIcon sx={{ fontSize: 18 }} />
                  </IconButton>

                  <Typography
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '1.5rem',
                      fontWeight: 900,
                      color: '#fff',
                      letterSpacing: '-0.02em',
                    }}
                  >
                    {matchThreshold}%
                  </Typography>

                  <IconButton
                    size="small"
                    onClick={() => updateThreshold(matchThreshold + 5)}
                    disabled={matchThreshold >= 95}
                    sx={{
                      color: TEXT,
                      backgroundColor: 'rgba(255, 255, 255, 0.05)',
                      '&:hover': { backgroundColor: 'rgba(255, 77, 0, 0.2)', color: ACCENT },
                      '&.Mui-disabled': { color: TEXT_MUTE, backgroundColor: 'transparent' },
                    }}
                  >
                    <AddIcon sx={{ fontSize: 18 }} />
                  </IconButton>
                </Box>

                {/* Quick Presets */}
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                  {[60, 70, 75, 80, 85].map((preset) => {
                    const active = matchThreshold === preset;
                    return (
                      <Button
                        key={preset}
                        size="small"
                        onClick={() => updateThreshold(preset)}
                        sx={{
                          flex: 1,
                          minWidth: 0,
                          py: 0.4,
                          px: 0,
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: '0.7rem',
                          fontWeight: active ? 800 : 500,
                          color: active ? '#fff' : TEXT_SEC,
                          backgroundColor: active ? 'rgba(255, 77, 0, 0.2)' : 'rgba(255, 255, 255, 0.03)',
                          border: `1px solid ${active ? ACCENT : 'rgba(255, 255, 255, 0.06)'}`,
                          borderRadius: 0.75,
                          '&:hover': {
                            backgroundColor: 'rgba(255, 77, 0, 0.12)',
                            borderColor: ACCENT,
                          },
                        }}
                      >
                        {preset}%
                      </Button>
                    );
                  })}
                </Box>
              </Box>

              {/* Column 2: Parallel Evaluation Concurrency */}
              <Box
                sx={{
                  p: 2.5,
                  backgroundColor: '#0A0A0A',
                  border: `1px solid ${
                    hybridModeEnabled
                      ? 'rgba(45, 212, 191, 0.28)'
                      : runtimeCappedByFreeLock
                        ? 'rgba(245, 158, 11, 0.32)'
                        : 'rgba(255, 255, 255, 0.08)'
                  }`,
                  borderRadius: 1.5,
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  gap: 2,
                }}
              >
                <Box>
                  <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1, gap: 1 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                      <Typography
                        sx={{
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: '0.72rem',
                          fontWeight: 700,
                          color: TEXT,
                          textTransform: 'uppercase',
                          letterSpacing: '0.08em',
                        }}
                      >
                        EVALUATION CONCURRENCY
                      </Typography>
                      {(hybridModeEnabled || runtimeCappedByFreeLock) && (
                        <LockOutlinedIcon
                          sx={{
                            fontSize: 13,
                            color: hybridModeEnabled ? '#2DD4BF' : manualFreeOnly ? '#22C55E' : '#F59E0B',
                          }}
                        />
                      )}
                    </Box>
                    <Typography
                      sx={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: '0.62rem',
                        fontWeight: 800,
                        px: 1,
                        py: 0.2,
                        borderRadius: 0.5,
                        whiteSpace: 'nowrap',
                        color: hybridModeEnabled
                          ? '#2DD4BF'
                          : runtimeCappedByFreeLock
                            ? manualFreeOnly
                              ? '#22C55E'
                              : '#F59E0B'
                            : concurrency >= 8
                              ? '#A855F7'
                              : concurrency >= 4
                                ? '#60A5FA'
                                : '#22C55E',
                        backgroundColor: hybridModeEnabled
                          ? 'rgba(45, 212, 191, 0.15)'
                          : runtimeCappedByFreeLock
                            ? manualFreeOnly
                              ? 'rgba(34, 197, 94, 0.15)'
                              : 'rgba(245, 158, 11, 0.15)'
                            : concurrency >= 8
                              ? 'rgba(168, 85, 247, 0.15)'
                              : concurrency >= 4
                                ? 'rgba(96, 165, 250, 0.15)'
                                : 'rgba(34, 197, 94, 0.15)',
                        border: `1px solid ${
                          hybridModeEnabled
                            ? 'rgba(45, 212, 191, 0.3)'
                            : runtimeCappedByFreeLock
                              ? manualFreeOnly
                                ? 'rgba(34, 197, 94, 0.35)'
                                : 'rgba(245, 158, 11, 0.35)'
                              : concurrency >= 8
                                ? 'rgba(168, 85, 247, 0.3)'
                                : concurrency >= 4
                                  ? 'rgba(96, 165, 250, 0.3)'
                                  : 'rgba(34, 197, 94, 0.3)'
                        }`,
                      }}
                    >
                      {hybridModeEnabled
                        ? 'HYBRID LOCK'
                        : runtimeCappedByFreeLock
                          ? `RUNTIME: ${FREE_ONLY_MAX_CONCURRENCY} (:FREE LOCK)`
                          : concurrency >= 8
                            ? 'HIGH SPEED'
                            : concurrency >= 4
                              ? 'BALANCED'
                              : 'FREE TIER'}
                    </Typography>
                  </Box>
                  <Typography sx={{ color: TEXT_SEC, fontSize: '0.75rem', lineHeight: 1.4 }}>
                    {hybridModeEnabled
                      ? 'Locked to 3 workers while Hybrid Mode is enabled so :free requests stay within 20 RPM.'
                      : runtimeCappedByFreeLock
                        ? manualFreeOnly
                          ? `Runtime capped to ${FREE_ONLY_MAX_CONCURRENCY} workers while Free Models Only is active. Your saved target (${concurrency}) is preserved for resume.`
                          : `Runtime clamped to ${FREE_ONLY_MAX_CONCURRENCY} workers while the $${spendCapUsd.toFixed(2)} :free lock is active. Your saved target (${concurrency}) is preserved for manual unlock.`
                        : 'Number of jobs evaluated concurrently. 1–3 for free tier models, 5–10 for paid models.'}
                  </Typography>
                </Box>

                {/* Tactile Stepper Box */}
                <Box
                  sx={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    backgroundColor: '#141414',
                    border: '1px solid rgba(255, 255, 255, 0.1)',
                    borderRadius: 1,
                    p: 1,
                  }}
                >
                  <IconButton
                    size="small"
                    aria-disabled={hybridModeEnabled}
                    onClick={() => updateConcurrency(concurrency - 1)}
                    disabled={!hybridModeEnabled && concurrency <= 1}
                    sx={{
                      color: hybridModeEnabled ? TEXT_MUTE : TEXT,
                      opacity: hybridModeEnabled ? 0.45 : 1,
                      backgroundColor: 'rgba(255, 255, 255, 0.05)',
                      '&:hover': {
                        backgroundColor: hybridModeEnabled
                          ? 'rgba(245, 158, 11, 0.15)'
                          : 'rgba(96, 165, 250, 0.2)',
                        color: hybridModeEnabled ? '#F59E0B' : '#60A5FA',
                      },
                      '&.Mui-disabled': { color: TEXT_MUTE, backgroundColor: 'transparent' },
                    }}
                  >
                    <RemoveIcon sx={{ fontSize: 18 }} />
                  </IconButton>

                  <Typography
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '1.5rem',
                      fontWeight: 900,
                      color: hybridModeEnabled ? '#2DD4BF' : '#60A5FA',
                      letterSpacing: '-0.02em',
                    }}
                  >
                    {concurrency} Workers
                  </Typography>

                  <IconButton
                    size="small"
                    aria-disabled={hybridModeEnabled}
                    onClick={() => updateConcurrency(concurrency + 1)}
                    disabled={!hybridModeEnabled && concurrency >= 50}
                    sx={{
                      color: hybridModeEnabled ? TEXT_MUTE : TEXT,
                      opacity: hybridModeEnabled ? 0.45 : 1,
                      backgroundColor: 'rgba(255, 255, 255, 0.05)',
                      '&:hover': {
                        backgroundColor: hybridModeEnabled
                          ? 'rgba(245, 158, 11, 0.15)'
                          : 'rgba(96, 165, 250, 0.2)',
                        color: hybridModeEnabled ? '#F59E0B' : '#60A5FA',
                      },
                      '&.Mui-disabled': { color: TEXT_MUTE, backgroundColor: 'transparent' },
                    }}
                  >
                    <AddIcon sx={{ fontSize: 18 }} />
                  </IconButton>
                </Box>

                {/* Quick Presets */}
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                  {[1, 3, 5, 8, 10].map((preset) => {
                    const active = concurrency === preset;
                    const dimmedForLock = hybridModeEnabled && preset !== HYBRID_LOCKED_CONCURRENCY;
                    return (
                      <Button
                        key={preset}
                        size="small"
                        aria-disabled={hybridModeEnabled}
                        onClick={() => updateConcurrency(preset)}
                        sx={{
                          flex: 1,
                          minWidth: 0,
                          py: 0.4,
                          px: 0,
                          opacity: dimmedForLock ? 0.45 : 1,
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: '0.7rem',
                          fontWeight: active ? 800 : 500,
                          color: active ? '#fff' : TEXT_SEC,
                          backgroundColor: active
                            ? hybridModeEnabled
                              ? 'rgba(45, 212, 191, 0.2)'
                              : 'rgba(96, 165, 250, 0.2)'
                            : 'rgba(255, 255, 255, 0.03)',
                          border: `1px solid ${
                            active
                              ? hybridModeEnabled
                                ? '#2DD4BF'
                                : '#60A5FA'
                              : 'rgba(255, 255, 255, 0.06)'
                          }`,
                          borderRadius: 0.75,
                          '&:hover': {
                            backgroundColor: hybridModeEnabled
                              ? 'rgba(245, 158, 11, 0.12)'
                              : 'rgba(96, 165, 250, 0.12)',
                            borderColor: hybridModeEnabled ? '#F59E0B' : '#60A5FA',
                          },
                        }}
                      >
                        {preset}
                      </Button>
                    );
                  })}
                </Box>
              </Box>
            </Box>
          </SettingCard>

          {/* Card 4: Scraper Engine (python-jobspy) */}
          <JobSpyEngineCard onFeedback={setFeedback} />

          {/* Card 5: Master PIN Security */}
          <MasterPinCard onFeedback={setFeedback} />
        </Box>

        {/* Feedback Snackbar (Center Only) */}
        <NotificationSnackbar
          open={Boolean(feedback)}
          message={feedback?.message ?? ''}
          severity={feedback?.severity ?? 'info'}
          onClose={() => setFeedback(null)}
        />
      </Box>
    </AppLayout>
  );
}
