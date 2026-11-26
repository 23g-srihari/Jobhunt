import { Box, Typography, alpha } from '@mui/material';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import OpenInNewIcon from '@mui/icons-material/OpenInNew';
import ScheduleIcon from '@mui/icons-material/Schedule';
import NotesIcon from '@mui/icons-material/Notes';
import { Activity } from '@/types/job';

interface ActivityTimelineTabProps {
  activities?: Activity[];
}

export const ActivityTimelineTab = ({ activities = [] }: ActivityTimelineTabProps) => {
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
      <Typography variant="subtitle1" sx={{ fontWeight: 600, fontSize: '0.9rem', color: '#fff' }}>
        Sweep &amp; Evaluation Logs
      </Typography>
      {activities.length === 0 ? (
        <Typography variant="body2" sx={{ color: 'text.secondary', fontSize: '0.82rem' }}>
          No sweep or pipeline logs recorded for this job yet.
        </Typography>
      ) : (
        activities.map((activity, index) => (
          <Box key={activity.id} sx={{ display: 'flex', gap: 2, position: 'relative' }}>
            <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', flexShrink: 0 }}>
              <Box
                sx={{
                  width: 36,
                  height: 36,
                  borderRadius: '50%',
                  backgroundColor: alpha(activity.color, 0.15),
                  border: '2px solid',
                  borderColor: activity.color,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  zIndex: 1,
                }}
              >
                {activity.type === 'status_change' && <CheckCircleIcon sx={{ fontSize: 16, color: activity.color }} />}
                {activity.type === 'applied' && <OpenInNewIcon sx={{ fontSize: 16, color: activity.color }} />}
                {activity.type === 'email' && <ScheduleIcon sx={{ fontSize: 16, color: activity.color }} />}
                {activity.type === 'note_added' && <NotesIcon sx={{ fontSize: 16, color: activity.color }} />}
                {activity.type === 'interview' && <ScheduleIcon sx={{ fontSize: 16, color: activity.color }} />}
              </Box>
              {index < activities.length - 1 && (
                <Box sx={{ width: 2, flex: 1, minHeight: 40, backgroundColor: '#262626', mt: 0.5 }} />
              )}
            </Box>
            <Box sx={{ flex: 1, pb: 2 }}>
              <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 2, mb: 0.25 }}>
                <Typography variant="body2" sx={{ fontWeight: 600, fontSize: '0.85rem', color: '#fff' }}>
                  {activity.title}
                </Typography>
                <Typography variant="caption" sx={{ color: 'text.secondary', fontSize: '0.7rem', flexShrink: 0 }}>
                  {activity.date}
                </Typography>
              </Box>
              <Typography variant="caption" sx={{ color: 'text.secondary', fontSize: '0.78rem' }}>
                {activity.description}
              </Typography>
            </Box>
          </Box>
        ))
      )}
    </Box>
  );
};
