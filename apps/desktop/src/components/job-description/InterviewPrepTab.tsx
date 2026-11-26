import { Box, Typography, Paper, alpha, List, ListItem, Stack, TextField, Button } from '@mui/material';
import HelpIcon from '@mui/icons-material/Help';
import InfoOutlinedIcon from '@mui/icons-material/InfoOutlined';
import StarIcon from '@mui/icons-material/Star';
import SaveIcon from '@mui/icons-material/Save';
import { Job } from '@/types/job';

interface InterviewPrepTabProps {
  job: Job;
  notes?: string;
  savingNotes?: boolean;
  onNotesChange?: (notes: string) => void;
  onSaveNotes?: () => void;
}

export const InterviewPrepTab = ({
  job,
  notes = '',
  savingNotes = false,
  onNotesChange,
  onSaveNotes,
}: InterviewPrepTabProps) => {
  const prepTopics = job.interviewPrepTopics || job.prep_kit?.technical_prep || [];
  const rounds = job.interviewRounds || [];
  const gaps = job.preferredSkills || [];
  const roleContext =
    job.prep_kit?.company_insight ||
    job.matchRationale ||
    `Preparation roadmap for ${job.title} at ${job.company}.`;

  return (
    <Box sx={{ mt: 1, display: 'flex', flexDirection: 'column', gap: 3 }}>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' }, gap: 3 }}>
        {/* Interview Context & Expected Rounds */}
        <Stack spacing={3}>
          <Paper sx={{ p: 3, backgroundColor: alpha('#3B82F6', 0.03), border: '1px solid', borderColor: alpha('#3B82F6', 0.2), borderRadius: 2 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1.5 }}>
              <InfoOutlinedIcon color="primary" />
              <Typography variant="h6" sx={{ fontWeight: 800, fontSize: '0.95rem', color: '#fff' }}>
                Role &amp; Fit Context
              </Typography>
            </Box>
            <Typography variant="body2" sx={{ color: '#ccc', lineHeight: 1.8, fontSize: '0.85rem' }}>
              {roleContext}
            </Typography>
          </Paper>

          <Paper sx={{ p: 3, backgroundColor: '#0A0A0A', border: '1px solid #262626', borderRadius: 2 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2 }}>
              <HelpIcon sx={{ color: '#FF4D00' }} />
              <Typography variant="h6" sx={{ fontWeight: 800, fontSize: '0.95rem', color: '#fff' }}>
                Expected Interview Rounds
              </Typography>
            </Box>
            {rounds.length > 0 ? (
              <List sx={{ p: 0 }}>
                {rounds.map((r, idx) => (
                  <ListItem key={`${r.round_number}-${idx}`} sx={{ px: 0, py: 1, alignItems: 'flex-start' }}>
                    <Typography sx={{ color: '#FF4D00', mr: 1.5, fontWeight: 800, fontFamily: "'JetBrains Mono'" }}>
                      R{r.round_number}.
                    </Typography>
                    <Box>
                      <Typography variant="body2" sx={{ color: '#fff', fontWeight: 600, fontSize: '0.85rem' }}>
                        {r.round_name}
                      </Typography>
                      <Typography variant="caption" sx={{ color: 'text.secondary', fontSize: '0.78rem' }}>
                        {r.focus_areas}
                      </Typography>
                    </Box>
                  </ListItem>
                ))}
              </List>
            ) : (
              <Typography variant="body2" sx={{ color: 'text.secondary', fontSize: '0.82rem' }}>
                No round-by-round breakdown returned by the AI evaluator for this posting.
              </Typography>
            )}
          </Paper>
        </Stack>

        {/* Technical Prep Topics & Candidate Notes */}
        <Stack spacing={3}>
          <Paper sx={{ p: 3, backgroundColor: '#0A0A0A', border: '1px solid #262626', borderRadius: 2 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2 }}>
              <StarIcon sx={{ color: '#22C55E' }} />
              <Typography variant="h6" sx={{ fontWeight: 800, fontSize: '0.95rem', color: '#fff' }}>
                Technical Preparation Topics
              </Typography>
            </Box>
            {prepTopics.length > 0 || gaps.length > 0 ? (
              <List sx={{ p: 0 }}>
                {prepTopics.map((topic, idx) => (
                  <ListItem key={`topic-${idx}`} sx={{ px: 0, py: 0.7, alignItems: 'center' }}>
                    <Box sx={{ width: 6, height: 6, borderRadius: '50%', backgroundColor: '#22C55E', mr: 1.5, flexShrink: 0 }} />
                    <Typography variant="body2" sx={{ color: '#ddd', fontSize: '0.85rem' }}>
                      {topic}
                    </Typography>
                  </ListItem>
                ))}
                {gaps.map((gap, idx) => (
                  <ListItem key={`gap-${idx}`} sx={{ px: 0, py: 0.7, alignItems: 'center' }}>
                    <Box sx={{ width: 6, height: 6, borderRadius: '50%', backgroundColor: '#F59E0B', mr: 1.5, flexShrink: 0 }} />
                    <Typography variant="body2" sx={{ color: '#FDE68A', fontSize: '0.85rem' }}>
                      Gap to review: {gap}
                    </Typography>
                  </ListItem>
                ))}
              </List>
            ) : (
              <Typography variant="body2" sx={{ color: 'text.secondary', fontSize: '0.82rem' }}>
                No specific prep topics generated for this role yet.
              </Typography>
            )}
          </Paper>

          {/* Preparation Notes Editor */}
          <Paper sx={{ p: 3, backgroundColor: '#0A0A0A', border: '1px solid #262626', borderRadius: 2 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
              <Typography variant="h6" sx={{ fontWeight: 800, fontSize: '0.95rem', color: '#fff' }}>
                Interview Notes
              </Typography>
              {onSaveNotes && (
                <Button
                  size="small"
                  variant="outlined"
                  disabled={savingNotes}
                  startIcon={<SaveIcon sx={{ fontSize: 14 }} />}
                  onClick={onSaveNotes}
                  sx={{
                    borderColor: '#FF4D00',
                    color: '#FF4D00',
                    fontSize: '0.72rem',
                    fontWeight: 700,
                    '&:hover': { backgroundColor: 'rgba(255, 77, 0, 0.1)', borderColor: '#FF4D00' },
                  }}
                >
                  {savingNotes ? 'Saving...' : 'Save Notes'}
                </Button>
              )}
            </Box>
            <TextField
              multiline
              rows={4}
              fullWidth
              value={notes}
              onChange={(e) => onNotesChange?.(e.target.value)}
              placeholder="Jot down company talking points, question outlines, or recruiter notes..."
              sx={{
                '& .MuiOutlinedInput-root': {
                  backgroundColor: '#050505',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.8rem',
                  color: '#fff',
                  '& fieldset': { borderColor: '#262626' },
                },
              }}
            />
          </Paper>
        </Stack>
      </Box>
    </Box>
  );
};
