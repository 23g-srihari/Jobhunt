import { Alert, AlertColor, Snackbar } from '@mui/material';

export interface NotificationSnackbarProps {
  open: boolean;
  message: string;
  severity: AlertColor;
  onClose: () => void;
  autoHideDuration?: number;
}

export default function NotificationSnackbar({
  open,
  message,
  severity,
  onClose,
  autoHideDuration = 3500,
}: NotificationSnackbarProps) {
  return (
    <Snackbar
      open={open}
      autoHideDuration={autoHideDuration}
      onClose={onClose}
      anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
    >
      <Alert
        onClose={onClose}
        severity={severity}
        sx={{
          backgroundColor: '#1E1E1E',
          color: '#FFFFFF',
          border: '1px solid #333333',
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: '0.8rem',
        }}
      >
        {message}
      </Alert>
    </Snackbar>
  );
}
