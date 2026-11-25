export const APP_THEME = {
  colors: {
    primary: '#FF4D00',
    primaryHover: '#FF6B26',
    background: '#050505',
    surface: '#0F0F0F',
    surfaceSubtle: '#141414',
    border: 'rgba(255, 255, 255, 0.08)',
    borderHover: 'rgba(255, 255, 255, 0.16)',
    activeBorder: '#FF4D00',
  },
  typography: {
    header: "'Chakra Petch', sans-serif",
    body: "'Inter', sans-serif",
    mono: "'JetBrains Mono', monospace",
  },
  text: {
    primary: '#FFFFFF',
    secondary: '#888888',
    disabled: '#444444',
  },
  divider: 'rgba(255, 255, 255, 0.06)',
  success: '#22C55E',
  warning: '#F59E0B',
  error: '#EF4444',
  info: '#3B82F6',
} as const;

export const API_CONFIG = {
  timeout: 30000,
  baseUrl: import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000/api',
} as const;

export const KANBAN_STAGES = [
  { id: 'SAVED', label: 'Saved', color: '#FFFFFF' },
  { id: 'APPLIED', label: 'Applied', color: '#00A3FF' },
  { id: 'INTERVIEWING', label: 'Interviewing', color: '#A855F7' },
  { id: 'OFFERED', label: 'Offered', color: '#22C55E' },
] as const;
