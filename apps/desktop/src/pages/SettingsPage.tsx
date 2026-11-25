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
  Snackbar,
  Alert,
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
import AppLayout from '@/components/layout/AppLayout';
import {
  matchingService,
  MatchingSettings,
  MatchingSettingsUpdatePayload,
  OpenRouterModelItem,
} from '@/services/matchingService';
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

export interface ModelOption {
  id: string;
  name: string;
  provider: string;
  contextLength?: number;
  promptPricePerM?: number;
  cachedPricePerM?: number;
  completionPricePerM?: number;
  isFree?: boolean;
}

export const POPULAR_FALLBACK_MODELS: ModelOption[] = [
  { id: 'deepseek/deepseek-chat', name: 'DeepSeek V3 (Recommended)', provider: 'DeepSeek', contextLength: 64000, promptPricePerM: 0.14, completionPricePerM: 0.28, isFree: false },
  { id: 'deepseek/deepseek-r1', name: 'DeepSeek R1', provider: 'DeepSeek', contextLength: 64000, promptPricePerM: 0.55, completionPricePerM: 2.19, isFree: false },
  { id: 'anthropic/claude-3.5-sonnet', name: 'Claude 3.5 Sonnet', provider: 'Anthropic', contextLength: 200000, promptPricePerM: 3.0, completionPricePerM: 15.0, isFree: false },
  { id: 'anthropic/claude-3.5-haiku', name: 'Claude 3.5 Haiku', provider: 'Anthropic', contextLength: 200000, promptPricePerM: 0.8, completionPricePerM: 4.0, isFree: false },
  { id: 'openai/gpt-4o', name: 'GPT-4o', provider: 'OpenAI', contextLength: 128000, promptPricePerM: 2.5, completionPricePerM: 10.0, isFree: false },
  { id: 'openai/gpt-4o-mini', name: 'GPT-4o Mini', provider: 'OpenAI', contextLength: 128000, promptPricePerM: 0.15, completionPricePerM: 0.6, isFree: false },
  { id: 'google/gemini-2.5-flash', name: 'Gemini 2.5 Flash', provider: 'Google', contextLength: 1048576, promptPricePerM: 0.1, completionPricePerM: 0.4, isFree: false },
  { id: 'google/gemini-2.5-pro', name: 'Gemini 2.5 Pro', provider: 'Google', contextLength: 2097152, promptPricePerM: 1.25, completionPricePerM: 5.0, isFree: false },
  { id: 'nvidia/nemotron-3.5-lightning:free', name: 'Nemotron 3.5 Lightning (Free)', provider: 'NVIDIA', contextLength: 128000, promptPricePerM: 0.0, completionPricePerM: 0.0, isFree: true },
  { id: 'meta-llama/llama-3.3-70b-instruct', name: 'Llama 3.3 70B', provider: 'Meta', contextLength: 131072, promptPricePerM: 0.12, completionPricePerM: 0.3, isFree: false },
  { id: 'qwen/qwen-2.5-72b-instruct', name: 'Qwen 2.5 72B', provider: 'Qwen', contextLength: 131072, promptPricePerM: 0.35, completionPricePerM: 0.4, isFree: false },
];

export function formatModelPrice(val?: number): string {
  if (val === undefined || val === null || isNaN(val) || val === 0) return '$0';
  const rounded = Number(val.toFixed(4));
  return `$${rounded}`;
}

export default function SettingsPage() {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [loadingModels, setLoadingModels] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const [isEditingKey, setIsEditingKey] = useState(false);

  const [hasApiKey, setHasApiKey] = useState(false);
  const [maskedKey, setMaskedKey] = useState('');
  const [openRouterKey, setOpenRouterKey] = useState('');
  const [selectedModel, setSelectedModel] = useState('deepseek/deepseek-chat');
  const [concurrency, setConcurrency] = useState<number>(5);
  const [matchThreshold, setMatchThreshold] = useState<number>(70);
  const [isModelAvailable, setIsModelAvailable] = useState<boolean | null>(null);
  const [searchInputValue, setSearchInputValue] = useState('');
  const [availableModels, setAvailableModels] = useState<ModelOption[]>(POPULAR_FALLBACK_MODELS);

  const [feedback, setFeedback] = useState<{ message: string; severity: 'success' | 'error' } | null>(null);

  const saveTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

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
        if (data.concurrency !== undefined) {
          setConcurrency(data.concurrency);
        }
        if (data.match_threshold !== undefined) {
          setMatchThreshold(data.match_threshold);
        }
      }

      await loadOpenRouterModels(false);
    } catch (err) {
      console.error('Failed to fetch settings from backend:', err);
    } finally {
      setLoading(false);
    }
  }, [loadOpenRouterModels]);

  useEffect(() => {
    fetchSettings();
  }, [fetchSettings]);

  const autoSaveSettings = useCallback(
    async (
      keyToSave: string,
      modelToSave: string,
      concurrencyToSave: number,
      thresholdToSave: number
    ) => {
      setSaving(true);
      try {
        const payload: MatchingSettingsUpdatePayload = {
          selected_model: modelToSave,
          concurrency: concurrencyToSave,
          match_threshold: thresholdToSave,
        };
        if (keyToSave.trim()) {
          payload.openrouter_api_key = keyToSave.trim();
        }

        const res = await matchingService.updateSettings(payload);

        if (res) {
          setHasApiKey(res.has_api_key);
          setMaskedKey(res.masked_api_key);
          if (res.is_model_available !== undefined) {
            setIsModelAvailable(res.is_model_available);
          }
          if (res.concurrency !== undefined) {
            setConcurrency(res.concurrency);
          }
          if (res.match_threshold !== undefined) {
            setMatchThreshold(res.match_threshold);
          }
          if (keyToSave.trim()) {
            setOpenRouterKey('');
            setIsEditingKey(false);
          }
        }
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : 'Failed to save settings';
        setFeedback({ message: msg, severity: 'error' });
      } finally {
        setSaving(false);
      }
    },
    []
  );

  const debouncedSave = useCallback(
    (
      keyToSave: string,
      modelToSave: string,
      concurrencyToSave: number,
      thresholdToSave: number
    ) => {
      if (saveTimeoutRef.current) {
        clearTimeout(saveTimeoutRef.current);
      }
      saveTimeoutRef.current = setTimeout(() => {
        autoSaveSettings(keyToSave, modelToSave, concurrencyToSave, thresholdToSave);
      }, 1000);
    },
    [autoSaveSettings]
  );

  const handleKeyChange = (val: string) => {
    setOpenRouterKey(val);
    debouncedSave(val, selectedModel, concurrency, matchThreshold);
  };

  const handleSaveKey = async () => {
    if (!openRouterKey.trim()) return;
    await autoSaveSettings(openRouterKey, selectedModel, concurrency, matchThreshold);
    setIsEditingKey(false);
    setFeedback({ message: 'OpenRouter API key updated successfully', severity: 'success' });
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
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to delete API key';
      setFeedback({ message: msg, severity: 'error' });
    } finally {
      setSaving(false);
    }
  };

  const handleModelChange = (modelId: string) => {
    if (!modelId) return;
    setSelectedModel(modelId);
    debouncedSave(openRouterKey, modelId, concurrency, matchThreshold);
    const modelName = availableModels.find((m) => m.id === modelId)?.name || modelId;
    setFeedback({ message: `Active model set to ${modelName}`, severity: 'success' });
  };

  const updateThreshold = (newVal: number) => {
    const clamped = Math.min(95, Math.max(50, newVal));
    setMatchThreshold(clamped);
    debouncedSave(openRouterKey, selectedModel, concurrency, clamped);
  };

  const updateConcurrency = (newVal: number) => {
    const clamped = Math.min(20, Math.max(1, newVal));
    setConcurrency(clamped);
    debouncedSave(openRouterKey, selectedModel, clamped, matchThreshold);
  };

  const handleExplicitSave = async () => {
    if (saveTimeoutRef.current) {
      clearTimeout(saveTimeoutRef.current);
    }
    await autoSaveSettings(openRouterKey, selectedModel, concurrency, matchThreshold);
    setIsEditingKey(false);
    setFeedback({ message: 'Settings saved to backend', severity: 'success' });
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

  const isModelDecommissioned = useMemo(() => {
    if (loadingModels || loading) return false;
    if (isModelAvailable === false) return true;
    if (availableModels.length > POPULAR_FALLBACK_MODELS.length) {
      return !availableModels.some((m) => m.id === selectedModel);
    }
    return false;
  }, [loadingModels, loading, isModelAvailable, availableModels, selectedModel]);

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
          subtitle="Configure tactical AI matching engine, OpenRouter credentials, and model routing"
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

            {/* Display configured key with Edit/Delete icon OR Input Box */}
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

          {/* Card 2: Select Model */}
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
                  SELECT YOUR MODEL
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
                    placeholder="Search model"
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
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.25 }}>
                  <Typography sx={{ fontFamily: "'JetBrains Mono'", fontWeight: 800, fontSize: '0.98rem', color: '#fff' }}>
                    {currentModelObj ? currentModelObj.name : selectedModel.split('/')[1] || selectedModel}
                  </Typography>
                  <Typography
                    sx={{
                      fontFamily: "'JetBrains Mono'",
                      fontSize: '0.62rem',
                      fontWeight: 800,
                      color: isModelDecommissioned ? '#EF4444' : '#22C55E',
                      backgroundColor: isModelDecommissioned ? 'rgba(239, 68, 68, 0.15)' : 'rgba(34, 197, 94, 0.15)',
                      px: 0.8,
                      py: 0.2,
                      borderRadius: 0.5,
                      border: `1px solid ${isModelDecommissioned ? 'rgba(239, 68, 68, 0.3)' : 'rgba(34, 197, 94, 0.3)'}`,
                    }}
                  >
                    {isModelDecommissioned ? 'DECOMMISSIONED' : 'ACTIVE'}
                  </Typography>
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
          </SettingCard>

          {/* Card 3: Matching Parameters (2-Column Grid) */}
          <SettingCard>
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2.5 }}>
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
                      EVALUATION CONCURRENCY
                    </Typography>
                    <Typography
                      sx={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: '0.65rem',
                        fontWeight: 800,
                        px: 1,
                        py: 0.2,
                        borderRadius: 0.5,
                        color: concurrency >= 8 ? '#A855F7' : concurrency >= 4 ? '#60A5FA' : '#22C55E',
                        backgroundColor: concurrency >= 8 ? 'rgba(168, 85, 247, 0.15)' : concurrency >= 4 ? 'rgba(96, 165, 250, 0.15)' : 'rgba(34, 197, 94, 0.15)',
                        border: `1px solid ${concurrency >= 8 ? 'rgba(168, 85, 247, 0.3)' : concurrency >= 4 ? 'rgba(96, 165, 250, 0.3)' : 'rgba(34, 197, 94, 0.3)'}`,
                      }}
                    >
                      {concurrency >= 8 ? 'HIGH SPEED' : concurrency >= 4 ? 'BALANCED' : 'FREE TIER'}
                    </Typography>
                  </Box>
                  <Typography sx={{ color: TEXT_SEC, fontSize: '0.75rem', lineHeight: 1.4 }}>
                    Number of jobs evaluated concurrently. 1–3 for free tier models, 5–10 for paid models.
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
                    onClick={() => updateConcurrency(concurrency - 1)}
                    disabled={concurrency <= 1}
                    sx={{
                      color: TEXT,
                      backgroundColor: 'rgba(255, 255, 255, 0.05)',
                      '&:hover': { backgroundColor: 'rgba(96, 165, 250, 0.2)', color: '#60A5FA' },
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
                      color: '#60A5FA',
                      letterSpacing: '-0.02em',
                    }}
                  >
                    {concurrency} Workers
                  </Typography>

                  <IconButton
                    size="small"
                    onClick={() => updateConcurrency(concurrency + 1)}
                    disabled={concurrency >= 20}
                    sx={{
                      color: TEXT,
                      backgroundColor: 'rgba(255, 255, 255, 0.05)',
                      '&:hover': { backgroundColor: 'rgba(96, 165, 250, 0.2)', color: '#60A5FA' },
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
                    return (
                      <Button
                        key={preset}
                        size="small"
                        onClick={() => updateConcurrency(preset)}
                        sx={{
                          flex: 1,
                          minWidth: 0,
                          py: 0.4,
                          px: 0,
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: '0.7rem',
                          fontWeight: active ? 800 : 500,
                          color: active ? '#fff' : TEXT_SEC,
                          backgroundColor: active ? 'rgba(96, 165, 250, 0.2)' : 'rgba(255, 255, 255, 0.03)',
                          border: `1px solid ${active ? '#60A5FA' : 'rgba(255, 255, 255, 0.06)'}`,
                          borderRadius: 0.75,
                          '&:hover': {
                            backgroundColor: 'rgba(96, 165, 250, 0.12)',
                            borderColor: '#60A5FA',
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

          {/* Action Button: Save Configuration */}
          <Box sx={{ display: 'flex', justifyContent: 'flex-end', gap: 2 }}>
            <Button
              variant="contained"
              onClick={handleExplicitSave}
              disabled={saving}
              sx={{
                fontFamily: "'JetBrains Mono'",
                fontSize: '0.82rem',
                fontWeight: 900,
                px: 4,
                py: 1.25,
                backgroundColor: ACCENT,
                color: '#fff',
                '&:hover': {
                  backgroundColor: '#e04300',
                },
              }}
            >
              {saving ? 'SAVING...' : 'SAVE CONFIGURATION'}
            </Button>
          </Box>
        </Box>

        {/* Feedback Snackbar (Center Only) */}
        <Snackbar
          open={Boolean(feedback)}
          autoHideDuration={3500}
          onClose={() => setFeedback(null)}
          anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
        >
          {feedback ? (
            <Alert
              onClose={() => setFeedback(null)}
              severity={feedback.severity}
              sx={{
                backgroundColor: '#1E1E1E',
                color: '#FFFFFF',
                border: '1px solid #333333',
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.8rem',
              }}
            >
              {feedback.message}
            </Alert>
          ) : undefined}
        </Snackbar>
      </Box>
    </AppLayout>
  );
}
