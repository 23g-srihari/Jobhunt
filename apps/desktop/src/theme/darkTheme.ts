import { createTheme } from '@mui/material/styles';

export const darkTheme = createTheme({
  palette: {
    mode: 'dark',
    primary: {
      main: '#FF4D00', // Industrial Orange
      light: '#FF7533',
      dark: '#CC3D00',
      contrastText: '#050505',
    },
    secondary: {
      main: '#A3A3A3',
      light: '#E5E5E5',
      dark: '#525252',
    },
    success: {
      main: '#22C55E',
      light: '#4ADE80',
      dark: '#16A34A',
    },
    warning: {
      main: '#F59E0B',
      light: '#FBBF24',
      dark: '#D97706',
    },
    error: {
      main: '#EF4444',
      light: '#F87171',
      dark: '#DC2626',
    },
    background: {
      default: '#050505',
      paper: '#111111',
    },
    text: {
      primary: '#FFFFFF',
      secondary: '#888888',
      disabled: '#444444',
    },
    divider: 'rgba(255, 255, 255, 0.06)',
  },
  typography: {
    fontFamily: '"Chakra Petch", "JetBrains Mono", sans-serif',
    h1: {
      fontFamily: '"Chakra Petch", sans-serif',
      fontSize: '2.5rem',
      fontWeight: 700,
      letterSpacing: '-0.02em',
    },
    h2: {
      fontFamily: '"Chakra Petch", sans-serif',
      fontSize: '1.75rem',
      fontWeight: 700,
    },
    h3: {
      fontFamily: '"Chakra Petch", sans-serif',
      fontSize: '1.25rem',
      fontWeight: 600,
    },
    body1: {
      fontSize: '0.9375rem',
      lineHeight: 1.6,
    },
    body2: {
      fontSize: '0.8125rem',
      lineHeight: 1.5,
      fontFamily: '"JetBrains Mono", monospace',
    },
    button: {
      textTransform: 'none',
      fontWeight: 600,
      fontFamily: '"Chakra Petch", sans-serif',
    },
  },
  shape: {
    borderRadius: 4,
  },
  components: {
    MuiCssBaseline: {
      styleOverrides: {
        '*': {
          scrollbarWidth: 'thin',
          scrollbarColor: '#262626 transparent',
          '&::-webkit-scrollbar': {
            width: 5,
            height: 5,
          },
          '&::-webkit-scrollbar-track': {
            background: 'transparent',
          },
          '&::-webkit-scrollbar-thumb': {
            backgroundColor: '#262626',
            borderRadius: 999,
          },
          '&::-webkit-scrollbar-thumb:hover': {
            backgroundColor: '#3F3F46',
          },
        },
        body: {
          backgroundColor: '#050505',
          color: '#FFFFFF',
          margin: 0,
          padding: 0,
          overflowX: 'hidden',
        },
      },
    },
    MuiCard: {
      styleOverrides: {
        root: {
          backgroundColor: '#111111',
          border: '1px solid rgba(255, 255, 255, 0.06)',
          borderRadius: 4,
        },
      },
    },
  },
});
