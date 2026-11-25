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
  const displayActivities: Activity[] =
    activities.length > 0
      ? activities
      : [
          {
            id: 'act-1',
            type: 'applied',
            title: 'Application Discovered',
            date: 'Today, 2:40 PM',
            description: 'Scraped from LinkedIn and indexed into database.',
            color: '#3B82F6',
          },
          {
            id: 'act-2',
            type: 'status_change',
            title: 'AI Fit Evaluation Completed',
            date: 'Today, 2:42 PM',
            description: 'Evaluated with OpenRouter. Match score: 88%. Strong alignment with core skills.',
            color: '#22C55E',
          },
          {
            id: 'act-3',
            type: 'note_added',
            title: 'Tailored Pitch Generated',
            date: 'Today, 2:45 PM',
            description: 'Outreach pitch and technical prep topics ready for review.',
            color: '#FF4D00',
          },
        ];

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
      <Typography variant="subtitle1" sx={{ fontWeight: 600, fontSize: '0.9rem', color: '#fff' }}>
        Activity Timeline
      </Typography>
      {displayActivities.map((activity, index) => (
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
            {index < displayActivities.length - 1 && (
              <Box sx={{ width: 2, flex: 1, minHeight: 40, backgroundColor: '#262626', mt: 0.5 }} />
            )}
          </Box>
          <Box sx={{ flex: 1, pb: 2 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 0.25 }}>
              <Typography variant="body2" sx={{ fontWeight: 600, fontSize: '0.85rem', color: '#fff' }}>
                {activity.title}
              </Typography>
              <Typography variant="caption" sx={{ color: 'text.secondary', fontSize: '0.7rem' }}>
                {activity.date}
              </Typography>
            </Box>
            <Typography variant="caption" sx={{ color: 'text.secondary', fontSize: '0.78rem' }}>
              {activity.description}
            </Typography>
          </Box>
        </Box>
      ))}
    </Box>
  );
};
