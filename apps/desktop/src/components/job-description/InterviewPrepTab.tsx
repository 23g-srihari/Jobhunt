import { Box, Typography, Paper, alpha, List, ListItem, Stack, TextField, Button } from '@mui/material';
import HelpIcon from '@mui/icons-material/Help';
import InfoOutlinedIcon from '@mui/icons-material/InfoOutlined';
import StarIcon from '@mui/icons-material/Star';
import SaveIcon from '@mui/icons-material/Save';
import { Job } from '@/types/job';

interface InterviewPrepTabProps {
  job: Job;
  notes?: string;
  onNotesChange?: (notes: string) => void;
  onSaveNotes?: () => void;
}

export const InterviewPrepTab = ({
  job,
  notes = '',
  onNotesChange,
  onSaveNotes,
}: InterviewPrepTabProps) => {
  const currentKit = job.prep_kit || {
    company_insight: `${job.company} emphasizes rigorous software architecture, resilient scalable workflows, and cross-functional leadership. Interview loops typically stress real-world problem solving and system trade-offs.`,
    top_questions: [
      `How would you architect a high-throughput, fault-tolerant service at ${job.company}?`,
      `Walk us through a complex production bug or performance bottleneck you identified and resolved.`,
      `How do you balance tech debt versus shipping fast when scaling new features?`,
      `Explain your approach to concurrency, distributed data consistency, and failover.`,
    ],
    technical_prep: [
      `Core competencies: ${job.requiredSkills?.join(', ') || 'System Design, React, and Cloud infrastructure'}`,
      `P99 latency optimization & distributed caching`,
      `Database partitioning, indexing & read replicas`,
      `State management, micro-frontends & API contract design`,
    ],
    star_answers: [
      `Situation: High traffic surge caused p99 latency degradation. Task: Stabilize core API endpoints. Action: Introduced Redis caching and read replicas. Result: Cut p99 latency by 65%.`,
      `Situation: Complex microservice refactor required zero downtime. Task: Migrate live user data. Action: Used dual-write & feature flagging pattern. Result: Successfully migrated with 0 customer impact.`,
    ],
  };

  return (
    <Box sx={{ mt: 1, display: 'flex', flexDirection: 'column', gap: 3 }}>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' }, gap: 3 }}>
        {/* Top Questions & Company Context */}
        <Stack spacing={3}>
          {/* Company Context */}
          <Paper sx={{ p: 3, backgroundColor: alpha('#3B82F6', 0.03), border: '1px solid', borderColor: alpha('#3B82F6', 0.2), borderRadius: 2 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1.5 }}>
              <InfoOutlinedIcon color="primary" />
              <Typography variant="h6" sx={{ fontWeight: 800, fontSize: '0.95rem', color: '#fff' }}>
                Company Intelligence
              </Typography>
            </Box>
            <Typography variant="body2" sx={{ color: '#ccc', lineHeight: 1.8, fontStyle: 'italic', fontSize: '0.85rem' }}>
              &ldquo;{currentKit.company_insight}&rdquo;
            </Typography>
          </Paper>

          {/* Questions to Expect */}
          <Paper sx={{ p: 3, backgroundColor: '#0A0A0A', border: '1px solid #262626', borderRadius: 2 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2 }}>
              <HelpIcon sx={{ color: '#FF4D00' }} />
              <Typography variant="h6" sx={{ fontWeight: 800, fontSize: '0.95rem', color: '#fff' }}>
                Anticipated Technical Questions
              </Typography>
            </Box>
            <List sx={{ p: 0 }}>
              {currentKit.top_questions.map((q, idx) => (
                <ListItem key={idx} sx={{ px: 0, py: 1, alignItems: 'flex-start' }}>
                  <Typography sx={{ color: '#FF4D00', mr: 1.5, fontWeight: 800, fontFamily: "'JetBrains Mono'" }}>
                    Q{idx + 1}.
                  </Typography>
                  <Typography variant="body2" sx={{ color: '#ddd', fontSize: '0.85rem', lineHeight: 1.6 }}>
                    {q}
                  </Typography>
                </ListItem>
              ))}
            </List>
          </Paper>
        </Stack>

        {/* Technical Prep & Candidate Notes */}
        <Stack spacing={3}>
          {/* Technical Preparation Topics */}
          <Paper sx={{ p: 3, backgroundColor: '#0A0A0A', border: '1px solid #262626', borderRadius: 2 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2 }}>
              <StarIcon sx={{ color: '#22C55E' }} />
              <Typography variant="h6" sx={{ fontWeight: 800, fontSize: '0.95rem', color: '#fff' }}>
                System Architecture Topics
              </Typography>
            </Box>
            <List sx={{ p: 0 }}>
              {currentKit.technical_prep.map((topic, idx) => (
                <ListItem key={idx} sx={{ px: 0, py: 0.8, alignItems: 'center' }}>
                  <Box sx={{ width: 6, height: 6, borderRadius: '50%', backgroundColor: '#22C55E', mr: 1.5 }} />
                  <Typography variant="body2" sx={{ color: '#ddd', fontSize: '0.85rem' }}>
                    {topic}
                  </Typography>
                </ListItem>
              ))}
            </List>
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
                  Save Notes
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
