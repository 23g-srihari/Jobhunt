import { useState } from 'react';
import { Box, Typography, IconButton, Button, Popover } from '@mui/material';
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import CloseIcon from '@mui/icons-material/Close';

interface CalendarPopupProps {
  anchorEl: HTMLElement | null;
  onClose: () => void;
  onSelect: (start: string | null, end: string | null) => void;
  selectedStart: string | null;
  selectedEnd: string | null;
}

export const CalendarPopup = ({
  anchorEl,
  onClose,
  onSelect,
  selectedStart,
  selectedEnd,
}: CalendarPopupProps) => {
  const [viewDate, setViewDate] = useState(new Date());
  const [selectingEnd, setSelectingEnd] = useState(false);
  const [tempStart, setTempStart] = useState<string | null>(selectedStart);
  const [tempEnd, setTempEnd] = useState<string | null>(selectedEnd);

  const daysInMonth = new Date(viewDate.getFullYear(), viewDate.getMonth() + 1, 0).getDate();
  const firstDayOfMonth = new Date(viewDate.getFullYear(), viewDate.getMonth(), 1).getDay();
  const monthName = viewDate.toLocaleString('default', { month: 'long' });

  const days: (number | null)[] = [];
  for (let i = 0; i < firstDayOfMonth; i++) days.push(null);
  for (let i = 1; i <= daysInMonth; i++) days.push(i);

  const getDateString = (day: number) =>
    `${viewDate.getFullYear()}-${String(viewDate.getMonth() + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`;

  const isInRange = (day: number) => {
    if (!tempStart || !tempEnd) return false;
    const date = new Date(getDateString(day));
    return date >= new Date(tempStart) && date <= new Date(tempEnd);
  };

  const isSelected = (day: number) => {
    const dateStr = getDateString(day);
    return dateStr === tempStart || dateStr === tempEnd;
  };

  const handleDayClick = (day: number) => {
    const dateStr = getDateString(day);
    if (!tempStart || selectingEnd === false) {
      setTempStart(dateStr);
      setTempEnd(null);
      setSelectingEnd(true);
    } else {
      if (new Date(dateStr) < new Date(tempStart)) {
        setTempStart(dateStr);
        setTempEnd(null);
      } else {
        setTempEnd(dateStr);
        setSelectingEnd(false);
      }
    }
  };

  const handleClear = () => {
    setTempStart(null);
    setTempEnd(null);
    setSelectingEnd(false);
  };

  const handleApply = () => {
    onSelect(tempStart, tempEnd);
    onClose();
  };

  const open = Boolean(anchorEl);

  return (
    <Popover
      open={open}
      anchorEl={anchorEl}
      onClose={onClose}
      anchorOrigin={{
        vertical: 'bottom',
        horizontal: 'left',
      }}
      transformOrigin={{
        vertical: 'top',
        horizontal: 'left',
      }}
      slotProps={{
        paper: {
          sx: {
            backgroundColor: '#0F0F0F',
            border: '1px solid #262626',
            borderRadius: 3,
            p: 2.5,
            minWidth: 300,
            maxWidth: { xs: '95vw', sm: 320 },
            boxShadow: '0 8px 32px rgba(0,0,0,0.4)',
            mt: 1,
          },
        },
      }}
    >
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
        <Typography variant="subtitle2" sx={{ fontWeight: 700, fontSize: '0.85rem', color: '#fff' }}>
          Filter by Date
        </Typography>
        <IconButton size="small" onClick={onClose} sx={{ color: 'text.secondary', p: 0.5 }}>
          <CloseIcon sx={{ fontSize: 16 }} />
        </IconButton>
      </Box>

      {/* Month Navigator */}
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
        <IconButton
          size="small"
          onClick={() => setViewDate(new Date(viewDate.getFullYear(), viewDate.getMonth() - 1, 1))}
          sx={{ color: 'text.secondary' }}
        >
          <ChevronLeftIcon sx={{ fontSize: 18 }} />
        </IconButton>
        <Typography variant="body2" sx={{ fontWeight: 600, fontSize: '0.8rem', color: '#fff' }}>
          {monthName} {viewDate.getFullYear()}
        </Typography>
        <IconButton
          size="small"
          onClick={() => setViewDate(new Date(viewDate.getFullYear(), viewDate.getMonth() + 1, 1))}
          sx={{ color: 'text.secondary' }}
        >
          <ChevronRightIcon sx={{ fontSize: 18 }} />
        </IconButton>
      </Box>

      {/* Weekday Labels */}
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', gap: 0.5, mb: 1, textAlign: 'center' }}>
        {['S', 'M', 'T', 'W', 'T', 'F', 'S'].map((day, i) => (
          <Typography key={i} variant="caption" sx={{ color: 'text.secondary', fontSize: '0.65rem', fontWeight: 600 }}>
            {day}
          </Typography>
        ))}
      </Box>

      {/* Calendar Grid */}
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', gap: 0.5, mb: 2.5 }}>
        {days.map((day, index) => {
          if (!day) return <Box key={`empty-${index}`} sx={{ height: 28 }} />;
          const selected = isSelected(day);
          const inRange = isInRange(day);

          return (
            <Box
              key={day}
              onClick={() => handleDayClick(day)}
              sx={{
                height: 28,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                borderRadius: 1,
                cursor: 'pointer',
                fontSize: '0.75rem',
                fontWeight: selected ? 700 : 400,
                backgroundColor: selected ? '#FF4D00' : inRange ? 'rgba(255, 77, 0, 0.15)' : 'transparent',
                color: selected ? '#fff' : inRange ? '#FF4D00' : 'text.primary',
                '&:hover': {
                  backgroundColor: selected ? '#e04300' : 'rgba(255, 255, 255, 0.08)',
                },
              }}
            >
              {day}
            </Box>
          );
        })}
      </Box>

      {/* Action Footer */}
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <Button size="small" onClick={handleClear} sx={{ fontSize: '0.72rem', color: 'text.secondary' }}>
          Clear
        </Button>
        <Button
          size="small"
          variant="contained"
          onClick={handleApply}
          sx={{
            fontSize: '0.72rem',
            fontWeight: 700,
            backgroundColor: '#FF4D00',
            color: '#fff',
            '&:hover': { backgroundColor: '#e04300' },
          }}
        >
          Apply
        </Button>
      </Box>
    </Popover>
  );
};
