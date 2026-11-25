import { useState } from 'react';
import {
  Box,
  Typography,
  Chip,
  IconButton,
  TextField,
  Switch,
  FormControlLabel,
  Button,
} from '@mui/material';
import WorkIcon from '@mui/icons-material/Work';
import AddIcon from '@mui/icons-material/Add';
import DeleteIcon from '@mui/icons-material/Delete';
import { alpha } from '@mui/material/styles';
import BlockCard from './BlockCard';
import ProfileEditorDrawer from './ProfileEditorDrawer';
import { ExperienceItem } from '@/types/profile';

const TEXT_MUTE = '#555555';
const TEXT = '#FFFFFF';
const TEXT_SEC = '#888888';
const ACCENT = '#FF4D00';
const BORDER = 'rgba(255, 255, 255, 0.08)';

interface ExperienceSectionProps {
  experiences: ExperienceItem[];
  onChange: (experiences: ExperienceItem[]) => void;
  expanded: boolean;
  onToggle: () => void;
  onEdit: () => void;
  isEditing: boolean;
  onCloseEdit: () => void;
}

export default function ExperienceSection({
  experiences,
  onChange,
  expanded,
  onToggle,
  onEdit,
  isEditing,
  onCloseEdit,
}: ExperienceSectionProps) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [activeExperience, setActiveExperience] = useState<ExperienceItem | null>(null);

  const handleEdit = (exp: ExperienceItem) => {
    setActiveExperience(exp);
    setDrawerOpen(true);
  };

  const handleAdd = () => {
    const newExp: ExperienceItem = {
      id: Date.now().toString(),
      title: '',
      company: '',
      location: 'Bengaluru, India',
      startDate: new Date().toISOString().slice(0, 7),
      endDate: undefined,
      isCurrent: true,
      description: '',
    };
    setActiveExperience(newExp);
    setDrawerOpen(true);
  };

  const handleSave = (item: ExperienceItem) => {
    const exists = experiences.find((e) => e.id === item.id);
    if (exists) {
      onChange(experiences.map((e) => (e.id === item.id ? item : e)));
    } else {
      onChange([item, ...experiences]);
    }
    setDrawerOpen(false);
  };

  const handleRemove = (id: string) => {
    onChange(experiences.filter((e) => e.id !== id));
    setDrawerOpen(false);
  };

  return (
    <>
      <BlockCard
        title="Experience"
        icon={<WorkIcon sx={{ fontSize: 18 }} />}
        expanded={expanded}
        onToggle={onToggle}
        onEdit={onEdit}
        isEditing={isEditing}
        onCloseEdit={onCloseEdit}
        action={
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Typography
              sx={{
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '0.7rem',
                color: TEXT_MUTE,
              }}
            >
              {experiences.length} roles
            </Typography>
            {isEditing && (
              <IconButton
                size="small"
                onClick={handleAdd}
                sx={{
                  color: ACCENT,
                  '&:hover': { backgroundColor: alpha(ACCENT, 0.1) },
                }}
              >
                <AddIcon sx={{ fontSize: 16 }} />
              </IconButton>
            )}
          </Box>
        }
      >
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
          {experiences.length === 0 ? (
            <Typography variant="body2" sx={{ color: TEXT_SEC, fontStyle: 'italic', py: 2 }}>
              No experience added yet. Click the edit icon to add your work history.
            </Typography>
          ) : (
            experiences.map((exp, i) => (
              <Box
                key={exp.id}
                onClick={() => isEditing && handleEdit(exp)}
                sx={{
                  pb: 3,
                  borderBottom: i < experiences.length - 1 ? `1px solid ${BORDER}` : 'none',
                  cursor: isEditing ? 'pointer' : 'default',
                  transition: 'all 0.2s ease',
                  '&:hover': isEditing ? { transform: 'translateX(4px)' } : {},
                }}
              >
                <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                  <Box>
                    <Typography
                      sx={{
                        fontFamily: "'Chakra Petch', sans-serif",
                        fontSize: '1rem',
                        fontWeight: 600,
                        color: isEditing ? ACCENT : TEXT,
                      }}
                    >
                      {exp.title || 'Untitled Role'}
                    </Typography>
                    <Typography
                      sx={{
                        fontFamily: "'Chakra Petch', sans-serif",
                        fontSize: '0.85rem',
                        color: TEXT_SEC,
                      }}
                    >
                      {exp.company || 'Company Name'}
                    </Typography>
                  </Box>
                  <Chip
                    label={exp.isCurrent ? 'Current' : 'Past'}
                    size="small"
                    sx={{
                      backgroundColor: exp.isCurrent ? alpha('#22C55E', 0.1) : alpha('#fff', 0.05),
                      color: exp.isCurrent ? '#22C55E' : TEXT_SEC,
                      fontFamily: "'JetBrains Mono'",
                      fontSize: '0.6rem',
                      borderRadius: 1,
                    }}
                  />
                </Box>

                <Box sx={{ display: 'flex', gap: 2, mt: 1 }}>
                  <Typography
                    sx={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.7rem',
                      color: TEXT_MUTE,
                    }}
                  >
                    {exp.startDate} {exp.endDate ? `→ ${exp.endDate}` : '→ Present'}
                  </Typography>
                  {exp.location && (
                    <Typography
                      sx={{
                        fontFamily: "'JetBrains Mono'",
                        fontSize: '0.7rem',
                        color: TEXT_MUTE,
                      }}
                    >
                      @ {exp.location}
                    </Typography>
                  )}
                </Box>

                {exp.description && (
                  <Typography
                    sx={{
                      fontFamily: "'Chakra Petch', sans-serif",
                      fontSize: '0.85rem',
                      color: TEXT_SEC,
                      mt: 1.5,
                      lineHeight: 1.6,
                      display: '-webkit-box',
                      WebkitLineClamp: 3,
                      WebkitBoxOrient: 'vertical',
                      overflow: 'hidden',
                    }}
                  >
                    {exp.description}
                  </Typography>
                )}
              </Box>
            ))
          )}
        </Box>
      </BlockCard>

      <ProfileEditorDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title={activeExperience?.title ? `Edit ${activeExperience.title}` : 'New Experience'}
        section="experience"
      >
        {activeExperience && (
          <ExperienceDrawerForm
            experience={activeExperience}
            onSave={handleSave}
            onDelete={() => handleRemove(activeExperience.id)}
            onCancel={() => setDrawerOpen(false)}
          />
        )}
      </ProfileEditorDrawer>
    </>
  );
}

function ExperienceDrawerForm({
  experience,
  onSave,
  onDelete,
  onCancel,
}: {
  experience: ExperienceItem;
  onSave: (e: ExperienceItem) => void;
  onDelete: () => void;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState(experience.title);
  const [company, setCompany] = useState(experience.company);
  const [location, setLocation] = useState(experience.location || '');
  const [startDate, setStartDate] = useState(experience.startDate || '');
  const [endDate, setEndDate] = useState(experience.endDate || '');
  const [isCurrent, setIsCurrent] = useState(experience.isCurrent);
  const [description, setDescription] = useState(experience.description || '');

  const fieldStyle = {
    '& .MuiOutlinedInput-root': {
      backgroundColor: alpha('#fff', 0.02),
      fontFamily: "'Chakra Petch', sans-serif",
      fontSize: '0.9rem',
      color: TEXT,
      '& fieldset': { borderColor: BORDER },
      '&:hover fieldset': { borderColor: alpha(ACCENT, 0.5) },
      '&.Mui-focused fieldset': { borderColor: ACCENT },
    },
    '& .MuiInputLabel-root': {
      fontFamily: "'JetBrains Mono'",
      fontSize: '0.75rem',
      color: TEXT_MUTE,
      '&.Mui-focused': { color: ACCENT },
    },
  };

  const handleFormSave = () => {
    if (!title.trim() || !company.trim()) return;
    onSave({
      ...experience,
      title: title.trim(),
      company: company.trim(),
      location: location.trim(),
      startDate: startDate.trim(),
      endDate: isCurrent ? undefined : endDate.trim(),
      isCurrent,
      description: description.trim(),
    });
  };

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3.5, p: 3, pt: 1 }}>
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2.5 }}>
        <Typography
          sx={{
            fontFamily: "'JetBrains Mono'",
            fontSize: '0.65rem',
            color: ACCENT,
            textTransform: 'uppercase',
            fontWeight: 800,
          }}
        >
          Role Details
        </Typography>

        <TextField
          fullWidth
          size="small"
          label="Job Title"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          variant="outlined"
          sx={fieldStyle}
        />

        <TextField
          fullWidth
          size="small"
          label="Company"
          value={company}
          onChange={(e) => setCompany(e.target.value)}
          variant="outlined"
          sx={fieldStyle}
        />

        <TextField
          fullWidth
          size="small"
          label="Location"
          value={location}
          onChange={(e) => setLocation(e.target.value)}
          variant="outlined"
          sx={fieldStyle}
          placeholder="e.g. San Francisco, CA (or Remote)"
        />
      </Box>

      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
        <Typography
          sx={{
            fontFamily: "'JetBrains Mono'",
            fontSize: '0.65rem',
            color: ACCENT,
            textTransform: 'uppercase',
            fontWeight: 800,
          }}
        >
          Timeline
        </Typography>

        <Box sx={{ display: 'flex', gap: 2 }}>
          <TextField
            fullWidth
            size="small"
            label="Start Date (YYYY-MM)"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            placeholder="2023-01"
            sx={fieldStyle}
          />
          {!isCurrent && (
            <TextField
              fullWidth
              size="small"
              label="End Date (YYYY-MM)"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              placeholder="2024-05"
              sx={fieldStyle}
            />
          )}
        </Box>

        <FormControlLabel
          control={
            <Switch
              checked={isCurrent}
              onChange={(e) => setIsCurrent(e.target.checked)}
              sx={{
                '& .MuiSwitch-switchBase.Mui-checked': { color: ACCENT },
                '& .MuiSwitch-switchBase.Mui-checked + .MuiSwitch-track': { backgroundColor: ACCENT },
              }}
            />
          }
          label={
            <Typography sx={{ fontFamily: "'Chakra Petch'", fontSize: '0.85rem', color: TEXT_SEC }}>
              Current Role
            </Typography>
          }
        />
      </Box>

      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
        <Typography
          sx={{
            fontFamily: "'JetBrains Mono'",
            fontSize: '0.65rem',
            color: ACCENT,
            textTransform: 'uppercase',
            fontWeight: 800,
          }}
        >
          Description
        </Typography>
        <TextField
          fullWidth
          multiline
          rows={5}
          label="Achievements & Responsibilities"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          sx={fieldStyle}
        />
      </Box>

      <Box sx={{ display: 'flex', gap: 2, mt: 2 }}>
        <Button
          fullWidth
          variant="text"
          onClick={onCancel}
          sx={{ color: 'text.secondary', fontWeight: 700 }}
        >
          CANCEL
        </Button>
        <Button
          fullWidth
          variant="contained"
          onClick={handleFormSave}
          disabled={!title.trim() || !company.trim()}
          sx={{ fontWeight: 900, fontFamily: "'JetBrains Mono'" }}
        >
          SAVE EXPERIENCE
        </Button>
      </Box>

      {experience.id && (
        <Box sx={{ pt: 2, borderTop: `1px solid ${BORDER}` }}>
          <Button
            fullWidth
            startIcon={<DeleteIcon />}
            onClick={onDelete}
            sx={{
              color: '#EF4444',
              fontFamily: "'Chakra Petch'",
              fontSize: '0.8rem',
              '&:hover': { backgroundColor: alpha('#EF4444', 0.1) },
            }}
          >
            Remove Experience
          </Button>
        </Box>
      )}
    </Box>
  );
}
