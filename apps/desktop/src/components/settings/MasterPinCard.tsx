import { useState } from 'react';
import {
  Box,
  Typography,
  Button,
  TextField,
  InputAdornment,
  IconButton,
  Alert,
} from '@mui/material';
import LockOutlinedIcon from '@mui/icons-material/LockOutlined';
import VisibilityIcon from '@mui/icons-material/Visibility';
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff';
import EditIcon from '@mui/icons-material/Edit';
import AddIcon from '@mui/icons-material/Add';
import { useAuth } from '@/context/AuthContext';
import { authService } from '@/services/authService';
import {
  SettingCard,
  StatusBadge,
  ACCENT,
  TEXT,
  TEXT_SEC,
} from './SettingsComponents';

interface MasterPinCardProps {
  onFeedback: (feedback: { message: string; severity: 'success' | 'error' }) => void;
}

const PIN_PATTERN = /^\d{4}$/;

export function MasterPinCard({ onFeedback }: MasterPinCardProps) {
  const { isConfigured, refreshStatus, unlock } = useAuth();
  const configured = isConfigured === true;

  const [isEditing, setIsEditing] = useState(false);
  const [currentPin, setCurrentPin] = useState('');
  const [newPin, setNewPin] = useState('');
  const [confirmPin, setConfirmPin] = useState('');
  const [showPins, setShowPins] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [inlineError, setInlineError] = useState<string | null>(null);

  const resetForm = () => {
    setIsEditing(false);
    setCurrentPin('');
    setNewPin('');
    setConfirmPin('');
    setShowPins(false);
    setInlineError(null);
  };

  const handleDigitInput = (value: string, setter: (v: string) => void) => {
    const digitsOnly = value.replace(/\D/g, '').slice(0, 4);
    setter(digitsOnly);
    setInlineError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (configured && !PIN_PATTERN.test(currentPin)) {
      setInlineError('Enter your current 4-digit PIN.');
      return;
    }
    if (!PIN_PATTERN.test(newPin)) {
      setInlineError('New PIN must be exactly 4 digits.');
      return;
    }
    if (newPin !== confirmPin) {
      setInlineError('New PIN and confirmation do not match.');
      return;
    }
    if (configured && newPin === currentPin) {
      setInlineError('New PIN must be different from your current PIN.');
      return;
    }

    setSubmitting(true);
    setInlineError(null);
    try {
      if (!configured) {
        const res = await authService.setupPin(newPin);
        await refreshStatus();
        unlock();
        onFeedback({
          message: res.message || 'Master PIN configured successfully',
          severity: 'success',
        });
      } else {
        const res = await authService.resetPin(currentPin, newPin);
        onFeedback({
          message: res.message || 'Master PIN updated successfully',
          severity: 'success',
        });
      }
      resetForm();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to update Master PIN';
      setInlineError(msg);
      onFeedback({ message: msg, severity: 'error' });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <SettingCard>
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          mb: 1.5,
          gap: 2,
          flexWrap: 'wrap',
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
          <LockOutlinedIcon sx={{ color: ACCENT, fontSize: 20 }} />
          <Typography
            sx={{
              fontFamily: "'Chakra Petch', sans-serif",
              fontWeight: 700,
              fontSize: '1rem',
              color: TEXT,
            }}
          >
            MASTER PIN SECURITY
          </Typography>
        </Box>

        <StatusBadge
          active={configured}
          label={configured ? '4-DIGIT PIN ACTIVE' : 'NOT CONFIGURED'}
        />
      </Box>

      <Typography sx={{ color: TEXT_SEC, fontSize: '0.8rem', mb: 2, lineHeight: 1.5 }}>
        {configured
          ? 'Your Master PIN is stored locally using a salted one-way hash and cannot be viewed in plaintext. Update it anytime after verifying your current PIN.'
          : 'No Master PIN is currently configured in the local database. Create a 4-digit PIN to protect access to the app.'}
      </Typography>

      {!isEditing ? (
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 2,
            p: 1.5,
            backgroundColor: 'rgba(255,255,255,0.02)',
            border: '1px solid rgba(255,255,255,0.06)',
            borderRadius: 1,
          }}
        >
          <Box>
            <Typography
              sx={{
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.78rem',
                color: TEXT,
                letterSpacing: configured ? '0.2em' : '0.02em',
              }}
            >
              {configured ? '••••' : 'Not set'}
            </Typography>
            <Typography sx={{ fontSize: '0.7rem', color: TEXT_SEC }}>
              {configured ? 'Salted hash protected' : 'Setup required to lock startup'}
            </Typography>
          </Box>

          <Button
            size="small"
            variant="outlined"
            startIcon={configured ? <EditIcon sx={{ fontSize: 15 }} /> : <AddIcon sx={{ fontSize: 15 }} />}
            onClick={() => setIsEditing(true)}
            sx={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.72rem',
              fontWeight: 700,
              color: TEXT,
              borderColor: 'rgba(255,255,255,0.2)',
              '&:hover': {
                borderColor: ACCENT,
                color: ACCENT,
                backgroundColor: 'rgba(255, 77, 0, 0.08)',
              },
            }}
          >
            {configured ? 'CHANGE PIN' : 'CREATE PIN'}
          </Button>
        </Box>
      ) : (
        <Box component="form" onSubmit={handleSubmit} sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          {inlineError && (
            <Alert severity="error" sx={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.75rem' }}>
              {inlineError}
            </Alert>
          )}

          <Box
            sx={{
              display: 'grid',
              gridTemplateColumns: {
                xs: '1fr',
                sm: configured ? 'repeat(3, 1fr)' : 'repeat(2, 1fr)',
              },
              gap: 1.5,
            }}
          >
            {configured && (
              <TextField
                label="Current PIN"
                size="small"
                type={showPins ? 'text' : 'password'}
                value={currentPin}
                onChange={(e) => handleDigitInput(e.target.value, setCurrentPin)}
                inputProps={{ maxLength: 4, inputMode: 'numeric' }}
                placeholder="••••"
                InputProps={{
                  endAdornment: (
                    <InputAdornment position="end">
                      <IconButton
                        size="small"
                        onClick={() => setShowPins((prev) => !prev)}
                        sx={{ color: TEXT_SEC }}
                        aria-label={showPins ? 'Hide PIN digits' : 'Show PIN digits'}
                      >
                        {showPins ? <VisibilityOffIcon sx={{ fontSize: 16 }} /> : <VisibilityIcon sx={{ fontSize: 16 }} />}
                      </IconButton>
                    </InputAdornment>
                  ),
                }}
                sx={{
                  '& .MuiOutlinedInput-root': {
                    fontFamily: "'JetBrains Mono', monospace",
                    letterSpacing: '0.25em',
                  },
                }}
              />
            )}

            <TextField
              label={configured ? 'New 4-Digit PIN' : '4-Digit PIN'}
              size="small"
              type={showPins ? 'text' : 'password'}
              value={newPin}
              onChange={(e) => handleDigitInput(e.target.value, setNewPin)}
              inputProps={{ maxLength: 4, inputMode: 'numeric' }}
              placeholder="••••"
              InputProps={
                !configured
                  ? {
                      endAdornment: (
                        <InputAdornment position="end">
                          <IconButton
                            size="small"
                            onClick={() => setShowPins((prev) => !prev)}
                            sx={{ color: TEXT_SEC }}
                            aria-label={showPins ? 'Hide PIN digits' : 'Show PIN digits'}
                          >
                            {showPins ? <VisibilityOffIcon sx={{ fontSize: 16 }} /> : <VisibilityIcon sx={{ fontSize: 16 }} />}
                          </IconButton>
                        </InputAdornment>
                      ),
                    }
                  : undefined
              }
              sx={{
                '& .MuiOutlinedInput-root': {
                  fontFamily: "'JetBrains Mono', monospace",
                  letterSpacing: '0.25em',
                },
              }}
            />

            <TextField
              label={configured ? 'Confirm New PIN' : 'Confirm PIN'}
              size="small"
              type={showPins ? 'text' : 'password'}
              value={confirmPin}
              onChange={(e) => handleDigitInput(e.target.value, setConfirmPin)}
              inputProps={{ maxLength: 4, inputMode: 'numeric' }}
              placeholder="••••"
              sx={{
                '& .MuiOutlinedInput-root': {
                  fontFamily: "'JetBrains Mono', monospace",
                  letterSpacing: '0.25em',
                },
              }}
            />
          </Box>

          <Box sx={{ display: 'flex', justifyContent: 'flex-end', gap: 1.5 }}>
            <Button
              size="small"
              onClick={resetForm}
              disabled={submitting}
              sx={{
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.72rem',
                color: TEXT_SEC,
              }}
            >
              CANCEL
            </Button>
            <Button
              type="submit"
              size="small"
              variant="contained"
              disabled={submitting}
              sx={{
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.72rem',
                fontWeight: 800,
                backgroundColor: ACCENT,
                color: '#fff',
                '&:hover': { backgroundColor: '#e04300' },
              }}
            >
              {submitting
                ? configured
                  ? 'UPDATING...'
                  : 'CREATING...'
                : configured
                  ? 'UPDATE PIN'
                  : 'SET PIN'}
            </Button>
          </Box>
        </Box>
      )}
    </SettingCard>
  );
}
