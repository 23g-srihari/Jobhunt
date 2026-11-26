import { Box, Typography, Chip, alpha, Stack, Paper } from '@mui/material';
import CodeIcon from '@mui/icons-material/Code';
import PsychologyIcon from '@mui/icons-material/Psychology';
import { Job } from '@/types/job';

interface JobDescriptionTabProps {
  job: Job;
}

export const JobDescriptionTab = ({ job }: JobDescriptionTabProps) => {
  const ACCENT = '#FF4D00';

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      {/* MATCH INTELLIGENCE HUD */}
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: '1.5fr 1fr' }, gap: 3 }}>
        {/* TECHNICAL REQUIREMENTS */}
        <Paper sx={{ p: 3, bgcolor: '#0A0A0A', border: '1px solid #1A1A1A', borderRadius: 1 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 3 }}>
            <CodeIcon sx={{ color: ACCENT, fontSize: 20 }} />
            <Typography sx={{ fontFamily: "'Chakra Petch', sans-serif", fontWeight: 800, fontSize: '0.9rem', letterSpacing: '0.05em', color: '#fff' }}>
              TECHNICAL STACK MATCH
            </Typography>
          </Box>

          <Stack spacing={3}>
            {job.requiredSkills && job.requiredSkills.length > 0 && (
              <Box>
                <Typography variant="caption" sx={{ fontWeight: 900, color: 'text.secondary', display: 'block', mb: 1.5, letterSpacing: '0.1em' }}>
                  TOP MATCHING SKILLS
                </Typography>
                <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
                  {job.requiredSkills.map((skill) => (
                    <Chip
                      key={skill}
                      label={skill.toUpperCase()}
                      size="small"
                      sx={{
                        borderRadius: 0,
                        fontWeight: 900,
                        fontSize: '0.65rem',
                        fontFamily: "'JetBrains Mono', monospace",
                        backgroundColor: alpha('#22C55E', 0.1),
                        color: '#22C55E',
                        border: '1px solid',
                        borderColor: alpha('#22C55E', 0.2),
                      }}
                    />
                  ))}
                </Box>
              </Box>
            )}

            {job.preferredSkills && job.preferredSkills.length > 0 && (
              <Box>
                <Typography variant="caption" sx={{ fontWeight: 900, color: 'text.secondary', display: 'block', mb: 1.5, letterSpacing: '0.1em' }}>
                  CRITICAL GAPS / FOCUS AREAS
                </Typography>
                <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
                  {job.preferredSkills.map((skill) => (
                    <Chip
                      key={skill}
                      label={skill.toUpperCase()}
                      size="small"
                      sx={{
                        borderRadius: 0,
                        fontWeight: 900,
                        fontSize: '0.65rem',
                        fontFamily: "'JetBrains Mono', monospace",
                        backgroundColor: alpha('#F59E0B', 0.08),
                        color: '#F59E0B',
                        border: '1px solid',
                        borderColor: alpha('#F59E0B', 0.25),
                      }}
                    />
                  ))}
                </Box>
              </Box>
            )}

            {(!job.requiredSkills || job.requiredSkills.length === 0) &&
              (!job.preferredSkills || job.preferredSkills.length === 0) && (
                <Typography variant="body2" sx={{ color: 'text.secondary', fontSize: '0.82rem' }}>
                  No skill breakdown recorded for this evaluation.
                </Typography>
              )}
          </Stack>
        </Paper>

        {/* WHY THIS ROLE MATCHES TO MY RESUME */}
        <Paper sx={{ p: 3, bgcolor: alpha(ACCENT, 0.03), border: `1px solid ${alpha(ACCENT, 0.1)}`, borderRadius: 1, position: 'relative', overflow: 'hidden' }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1.5 }}>
            <PsychologyIcon sx={{ color: ACCENT }} />
            <Typography sx={{ fontFamily: "'Chakra Petch', sans-serif", fontWeight: 800, fontSize: '0.85rem', letterSpacing: '0.05em', color: '#fff' }}>
              WHY THIS ROLE MATCHES TO MY RESUME
            </Typography>
          </Box>
          {job.matchedResumeName && (
            <Typography
              variant="caption"
              sx={{
                display: 'block',
                mb: 1.5,
                color: ACCENT,
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.7rem',
              }}
            >
              MATCHED RESUME: {job.matchedResumeName.toUpperCase()} ({job.matchScore}%)
            </Typography>
          )}
          <Typography variant="body2" sx={{ lineHeight: 1.8, color: alpha('#fff', 0.85) }}>
            {job.matchRationale ||
              `Match score: ${job.matchScore}%. Evaluate technical requirements against your matched resume.`}
          </Typography>
        </Paper>
      </Box>

      {/* RAW DESCRIPTION */}
      <Paper sx={{ p: 4, bgcolor: '#0A0A0A', border: '1px solid #1A1A1A', borderRadius: 1 }}>
        <Typography sx={{ fontFamily: "'Chakra Petch', sans-serif", fontWeight: 800, mb: 3, fontSize: '0.85rem', color: 'text.secondary', letterSpacing: '0.1em' }}>
          FULL JOB DESCRIPTION (SOURCE: {(job.source || 'LINKEDIN').toUpperCase()})
        </Typography>
        <Typography variant="body2" sx={{ lineHeight: 2, color: 'rgba(255,255,255,0.7)', whiteSpace: 'pre-wrap', fontFamily: "'JetBrains Mono', monospace", fontSize: '0.85rem' }}>
          {job.jdRawText || job.description || 'No description available.'}
        </Typography>
      </Paper>
    </Box>
  );
};
