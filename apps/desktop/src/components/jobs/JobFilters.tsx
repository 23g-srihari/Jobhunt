import { useState } from 'react';
import { Box, TextField, InputAdornment, Chip, FormControl, Select, MenuItem, alpha } from '@mui/material';
import SearchIcon from '@mui/icons-material/Search';
import CalendarTodayIcon from '@mui/icons-material/CalendarToday';
import { CalendarPopup } from './CalendarPopup';

interface JobFiltersProps {
  searchQuery: string;
  onSearchChange: (query: string) => void;
  dateFilter: { startDate: string | null; endDate: string | null };
  onDateChange: (start: string | null, end: string | null) => void;
  sortBy?: string;
  onSortChange?: (sort: string) => void;
  minMatchScore: number;
  onMatchScoreChange: (score: number) => void;
}

export const JobFilters = ({
  searchQuery,
  onSearchChange,
  dateFilter,
  onDateChange,
  minMatchScore,
  onMatchScoreChange,
}: JobFiltersProps) => {
  const [calendarAnchor, setCalendarAnchor] = useState<HTMLElement | null>(null);

  return (
    <Box
      sx={{
        display: 'flex',
        flexDirection: { xs: 'column', lg: 'row' },
        gap: { xs: 1.5, lg: 2 },
        mb: 3,
        position: 'sticky',
        top: 0,
        zIndex: 10,
        backgroundColor: 'rgba(5, 5, 5, 0.95)',
        backdropFilter: 'blur(12px)',
        pt: 1,
        pb: 2,
        alignItems: { lg: 'center' },
      }}
    >
      <TextField
        placeholder="Search jobs, companies, locations..."
        size="small"
        value={searchQuery}
        onChange={(e) => onSearchChange(e.target.value)}
        data-search-input
        InputProps={{
          startAdornment: (
            <InputAdornment position="start">
              <SearchIcon sx={{ color: 'text.secondary', fontSize: 16 }} />
            </InputAdornment>
          ),
        }}
        sx={{
          flex: 1,
          minWidth: { xs: '100%', lg: 250 },
          '& .MuiOutlinedInput-root': {
            backgroundColor: '#0A0A0A',
            fontSize: '0.8rem',
            borderRadius: 2,
            borderColor: 'rgba(255, 255, 255, 0.1)',
            '&:hover fieldset': { borderColor: 'rgba(255, 255, 255, 0.25)' },
            '&.Mui-focused fieldset': { borderColor: '#FF4D00' },
          },
        }}
      />

      <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
        {/* Match Filter */}
        <FormControl size="small" sx={{ minWidth: 105 }}>
          <Select
            value={minMatchScore}
            onChange={(e) => onMatchScoreChange(Number(e.target.value))}
            sx={{
              backgroundColor: '#0A0A0A',
              fontSize: '0.75rem',
              height: 32,
              borderRadius: 2,
              color: '#fff',
              border: '1px solid #262626',
            }}
          >
            <MenuItem value={0}>Match %</MenuItem>
            <MenuItem value={70}>&gt; 70%</MenuItem>
            <MenuItem value={80}>&gt; 80%</MenuItem>
            <MenuItem value={90}>&gt; 90%</MenuItem>
          </Select>
        </FormControl>

        {/* Date Filter */}
        <Chip
          label={
            dateFilter.startDate || dateFilter.endDate
              ? `${dateFilter.startDate?.slice(5) || '?'} - ${dateFilter.endDate?.slice(5) || '?'}`
              : 'Dates'
          }
          onClick={(e) => setCalendarAnchor(e.currentTarget)}
          icon={<CalendarTodayIcon sx={{ fontSize: 12 }} />}
          sx={{
            height: 32,
            fontSize: '0.75rem',
            backgroundColor: dateFilter.startDate || dateFilter.endDate ? alpha('#A855F7', 0.15) : '#0A0A0A',
            color: dateFilter.startDate || dateFilter.endDate ? '#A855F7' : 'text.secondary',
            border: '1px solid',
            borderColor: dateFilter.startDate || dateFilter.endDate ? alpha('#A855F7', 0.5) : '#262626',
            cursor: 'pointer',
          }}
        />

        <CalendarPopup
          anchorEl={calendarAnchor}
          onClose={() => setCalendarAnchor(null)}
          onSelect={onDateChange}
          selectedStart={dateFilter.startDate}
          selectedEnd={dateFilter.endDate}
        />
      </Box>
    </Box>
  );
};
