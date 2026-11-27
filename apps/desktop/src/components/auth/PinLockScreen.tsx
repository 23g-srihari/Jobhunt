import { useState, useEffect, useRef, useCallback } from 'react';
import {
  Box,
  Typography,
  CircularProgress,
  alpha,
  useTheme,
} from '@mui/material';
import { authService } from '@/services/authService';
import { ApiError } from '@/services/client';

interface PinLockScreenProps {
  isConfigured: boolean;
  onUnlocked: () => void;
  onConfigured: () => Promise<void> | void;
}

type SetupStage = 'ENTER_INITIAL' | 'CONFIRM';

export default function PinLockScreen({
  isConfigured,
  onUnlocked,
  onConfigured,
}: PinLockScreenProps) {
  const theme = useTheme();

  // Digits array for 4 boxes
  const [digits, setDigits] = useState<string[]>(['', '', '', '']);
  const [setupStage, setSetupStage] = useState<SetupStage>('ENTER_INITIAL');
  const [firstPin, setFirstPin] = useState('');
  const [errorMsg, setErrorMsg] = useState('');
  const [isShaking, setIsShaking] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const inputRefs = [
    useRef<HTMLInputElement>(null),
    useRef<HTMLInputElement>(null),
    useRef<HTMLInputElement>(null),
    useRef<HTMLInputElement>(null),
  ];

  // Auto focus first box on mount or stage change
  useEffect(() => {
    inputRefs[0].current?.focus();
  }, [setupStage, isConfigured]);

  const triggerShake = useCallback((msg: string) => {
    setErrorMsg(msg);
    setIsShaking(true);
    setTimeout(() => {
      setIsShaking(false);
      setDigits(['', '', '', '']);
      inputRefs[0].current?.focus();
    }, 600);
  }, []);

  const handleCompletePin = useCallback(
    async (enteredPin: string) => {
      if (enteredPin.length !== 4) return;
      setIsSubmitting(true);
      setErrorMsg('');

      try {
        if (!isConfigured) {
          if (setupStage === 'ENTER_INITIAL') {
            setFirstPin(enteredPin);
            setDigits(['', '', '', '']);
            setSetupStage('CONFIRM');
            inputRefs[0].current?.focus();
          } else {
            if (enteredPin !== firstPin) {
              triggerShake('PINs do not match. Try again.');
              setSetupStage('ENTER_INITIAL');
              setFirstPin('');
              return;
            }

            await authService.setupPin(enteredPin);
            await onConfigured();
            onUnlocked();
          }
        } else {
          const result = await authService.verifyPin(enteredPin);
          if (result.valid) {
            onUnlocked();
          } else {
            triggerShake('Incorrect PIN. Please try again.');
          }
        }
      } catch (err: unknown) {
        console.error('PIN action error:', err);
        if (err instanceof ApiError && err.status === 409) {
          setSetupStage('ENTER_INITIAL');
          setFirstPin('');
          triggerShake('PIN is already configured. Please unlock.');
          await onConfigured();
        } else if (err instanceof ApiError && (err.status === 0 || err.status >= 500)) {
          triggerShake('Backend engine unavailable. Please retry.');
          await onConfigured();
        } else {
          triggerShake('Verification failed. Try again.');
        }
      } finally {
        setIsSubmitting(false);
      }
    },
    [isConfigured, setupStage, firstPin, triggerShake, onConfigured, onUnlocked]
  );

  const handleChange = (index: number, value: string) => {
    if (isSubmitting || isShaking) return;

    // Take only the last numeric digit if pasted or typed
    const digit = value.replace(/\D/g, '').slice(-1);
    const newDigits = [...digits];
    newDigits[index] = digit;
    setDigits(newDigits);
    setErrorMsg('');

    if (digit && index < 3) {
      inputRefs[index + 1].current?.focus();
    }

    const fullPin = newDigits.join('');
    if (fullPin.length === 4 && newDigits.every((d) => d !== '')) {
      handleCompletePin(fullPin);
    }
  };

  const handleKeyDown = (index: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Backspace' && !digits[index] && index > 0) {
      inputRefs[index - 1].current?.focus();
    }
  };

  const handlePaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    e.preventDefault();
    const pasted = e.clipboardData.getData('text').replace(/\D/g, '').slice(0, 4);
    if (!pasted) return;

    const newDigits = ['', '', '', ''];
    for (let i = 0; i < pasted.length; i++) {
      newDigits[i] = pasted[i];
    }
    setDigits(newDigits);

    if (pasted.length === 4) {
      inputRefs[3].current?.focus();
      handleCompletePin(pasted);
    } else {
      inputRefs[Math.min(pasted.length, 3)].current?.focus();
    }
  };

  const getTitle = () => {
    if (!isConfigured) {
      return setupStage === 'ENTER_INITIAL'
        ? 'CREATE PIN'
        : 'CONFIRM PIN';
    }
    return 'ENTER PIN TO UNLOCK';
  };

  return (
    <Box
      sx={{
        minHeight: '100vh',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'center',
        alignItems: 'center',
        backgroundColor: '#0A0A0A',
        position: 'relative',
        overflow: 'hidden',
        px: 2,
        '&::before': {
          content: '""',
          position: 'absolute',
          top: 0,
          left: 0,
          right: 0,
          bottom: 0,
          backgroundImage: `
            linear-gradient(rgba(255, 255, 255, 0.04) 1px, transparent 1px),
            linear-gradient(90deg, rgba(255, 255, 255, 0.04) 1px, transparent 1px)
          `,
          backgroundSize: '36px 36px',
          opacity: 0.5,
          zIndex: 0,
        },
      }}
    >
      <Box
        sx={{
          position: 'relative',
          zIndex: 1,
          maxWidth: 400,
          width: '100%',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          p: { xs: 4, sm: 5 },
          borderRadius: 2,
          backgroundColor: 'rgba(15, 15, 15, 0.88)',
          backdropFilter: 'blur(20px)',
          border: '1px solid rgba(255, 255, 255, 0.08)',
          boxShadow: '0 24px 60px rgba(0, 0, 0, 0.8)',
          transform: isShaking ? 'translateX(-10px)' : 'none',
          animation: isShaking ? 'shake 0.4s ease-in-out' : 'none',
          '@keyframes shake': {
            '0%, 100%': { transform: 'translateX(0)' },
            '20%, 60%': { transform: 'translateX(-8px)' },
            '40%, 80%': { transform: 'translateX(8px)' },
          },
        }}
      >
        {/* Title */}
        <Typography
          variant="h5"
          sx={{
            fontFamily: "'Chakra Petch', sans-serif",
            fontWeight: 800,
            fontSize: '1.35rem',
            letterSpacing: '0.06em',
            color: '#FFFFFF',
            textAlign: 'center',
            mb: errorMsg ? 1 : 4,
          }}
        >
          {getTitle()}
        </Typography>

        {/* Error message if wrong */}
        {errorMsg && (
          <Typography
            variant="body2"
            sx={{
              color: '#EF4444',
              fontWeight: 600,
              fontSize: '0.85rem',
              textAlign: 'center',
              mb: 3,
            }}
          >
            {errorMsg}
          </Typography>
        )}

        {/* 4 Clean Input Boxes */}
        <Box
          sx={{
            display: 'flex',
            gap: 2,
            mb: isSubmitting ? 2 : 1,
            justifyContent: 'center',
          }}
        >
          {[0, 1, 2, 3].map((index) => {
            const hasValue = Boolean(digits[index]);
            return (
              <Box
                key={index}
                component="input"
                ref={inputRefs[index]}
                type="password"
                inputMode="numeric"
                pattern="[0-9]*"
                maxLength={1}
                value={digits[index]}
                disabled={isSubmitting}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) =>
                  handleChange(index, e.target.value)
                }
                onKeyDown={(e: React.KeyboardEvent<HTMLInputElement>) =>
                  handleKeyDown(index, e)
                }
                onPaste={handlePaste}
                sx={{
                  width: { xs: 52, sm: 60 },
                  height: { xs: 58, sm: 66 },
                  textAlign: 'center',
                  fontSize: '1.8rem',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontWeight: 800,
                  color: theme.palette.primary.main,
                  backgroundColor: 'rgba(255, 255, 255, 0.03)',
                  border: `1.5px solid ${
                    hasValue
                      ? theme.palette.primary.main
                      : 'rgba(255, 255, 255, 0.12)'
                  }`,
                  borderRadius: 1.5,
                  outline: 'none',
                  boxShadow: hasValue
                    ? `0 0 16px ${alpha(theme.palette.primary.main, 0.25)}`
                    : 'none',
                  transition: 'all 0.15s ease',
                  '&:focus': {
                    borderColor: theme.palette.primary.main,
                    boxShadow: `0 0 20px ${alpha(theme.palette.primary.main, 0.4)}`,
                    backgroundColor: alpha(theme.palette.primary.main, 0.05),
                  },
                }}
              />
            );
          })}
        </Box>

        {isSubmitting && (
          <Box sx={{ mt: 1, display: 'flex', alignItems: 'center', gap: 1 }}>
            <CircularProgress size={16} color="primary" />
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              Verifying...
            </Typography>
          </Box>
        )}
      </Box>
    </Box>
  );
}
