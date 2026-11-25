import { useState } from 'react';
import {
  Box,
  Typography,
  Chip,
  IconButton,
  TextField,
  Button,
} from '@mui/material';
import SchoolIcon from '@mui/icons-material/School';
import AddIcon from '@mui/icons-material/Add';
import DeleteIcon from '@mui/icons-material/Delete';
import { alpha } from '@mui/material/styles';
import BlockCard from './BlockCard';
import ProfileEditorDrawer from './ProfileEditorDrawer';
import { EducationItem } from '@/types/profile';

const TEXT_MUTE = '#555555';
const TEXT = '#FFFFFF';
const TEXT_SEC = '#888888';
const ACCENT = '#FF4D00';
const BORDER = 'rgba(255, 255, 255, 0.08)';

interface EducationSectionProps {
  education: EducationItem[];
  onChange: (education: EducationItem[]) => void;
  expanded: boolean;
  onToggle: () => void;
  onEdit: () => void;
  isEditing: boolean;
  onCloseEdit: () => void;
}

export default function EducationSection({
  education,
  onChange,
  expanded,
  onToggle,
  onEdit,
  isEditing,
  onCloseEdit,
}: EducationSectionProps) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [activeEducation, setActiveEducation] = useState<EducationItem | null>(null);

  const handleEdit = (edu: EducationItem) => {
    setActiveEducation(edu);
    setDrawerOpen(true);
  };

  const handleAdd = () => {
    const newEdu: EducationItem = {
      id: Date.now().toString(),
      institution: '',
      degree: '',
      field: '',
      graduationDate: new Date().getFullYear().toString(),
      gpa: '',
    };
    setActiveEducation(newEdu);
    setDrawerOpen(true);
  };

  const handleSave = (item: EducationItem) => {
    const exists = education.find((e) => e.id === item.id);
    if (exists) {
      onChange(education.map((e) => (e.id === item.id ? item : e)));
    } else {
      onChange([...education, item]);
    }
    setDrawerOpen(false);
  };

  const handleRemove = (id: string) => {
    onChange(education.filter((e) => e.id !== id));
    setDrawerOpen(false);
  };

  return (
    <>
      <BlockCard
        title="Education"
        icon={<SchoolIcon sx={{ fontSize: 18 }} />}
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
              {education.length} degrees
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
          {education.length === 0 ? (
            <Typography variant="body2" sx={{ color: TEXT_SEC, fontStyle: 'italic', py: 2 }}>
              No education added yet. Click the edit icon to add degrees or credentials.
            </Typography>
          ) : (
            education.map((edu, i) => (
              <Box
                key={edu.id}
                onClick={() => isEditing && handleEdit(edu)}
                sx={{
                  pb: 3,
                  borderBottom: i < education.length - 1 ? `1px solid ${BORDER}` : 'none',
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
                      {edu.degree} in {edu.field}
                    </Typography>
                    <Typography
                      sx={{
                        fontFamily: "'Chakra Petch', sans-serif",
                        fontSize: '0.85rem',
                        color: TEXT_SEC,
                      }}
                    >
                      {edu.institution}
                    </Typography>
                  </Box>
                  {edu.gpa && (
                    <Chip
                      label={`GPA: ${edu.gpa}`}
                      size="small"
                      sx={{
                        backgroundColor: alpha(ACCENT, 0.1),
                        color: ACCENT,
                        fontFamily: "'JetBrains Mono'",
                        fontSize: '0.65rem',
                        height: 20,
                      }}
                    />
                  )}
                </Box>
                <Typography
                  sx={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.7rem',
                    color: TEXT_MUTE,
                    mt: 1,
                  }}
                >
                  Class of {edu.graduationDate}
                </Typography>
              </Box>
            ))
          )}
        </Box>
      </BlockCard>

      <ProfileEditorDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title={activeEducation?.institution ? `Edit ${activeEducation.institution}` : 'New Education'}
        section="education"
      >
        {activeEducation && (
          <EducationDrawerForm
            education={activeEducation}
            onSave={handleSave}
            onDelete={() => handleRemove(activeEducation.id)}
            onCancel={() => setDrawerOpen(false)}
          />
        )}
      </ProfileEditorDrawer>
    </>
  );
}

function EducationDrawerForm({
  education,
  onSave,
  onDelete,
  onCancel,
}: {
  education: EducationItem;
  onSave: (e: EducationItem) => void;
  onDelete: () => void;
  onCancel: () => void;
}) {
  const [institution, setInstitution] = useState(education.institution);
  const [degree, setDegree] = useState(education.degree);
  const [field, setField] = useState(education.field);
  const [graduationDate, setGraduationDate] = useState(education.graduationDate);
  const [gpa, setGpa] = useState(education.gpa || '');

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
    if (!institution.trim() || !degree.trim()) return;
    onSave({
      ...education,
      institution: institution.trim(),
      degree: degree.trim(),
      field: field.trim(),
      graduationDate: graduationDate.trim(),
      gpa: gpa.trim() || undefined,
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
          Academic Credentials
        </Typography>

        <TextField
          fullWidth
          size="small"
          label="Institution"
          value={institution}
          onChange={(e) => setInstitution(e.target.value)}
          sx={fieldStyle}
        />

        <TextField
          fullWidth
          size="small"
          label="Degree"
          value={degree}
          onChange={(e) => setDegree(e.target.value)}
          placeholder="e.g. B.S., M.S., Ph.D."
          sx={fieldStyle}
        />

        <TextField
          fullWidth
          size="small"
          label="Field of Study"
          value={field}
          onChange={(e) => setField(e.target.value)}
          placeholder="e.g. Computer Science"
          sx={fieldStyle}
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
          Performance & Timeline
        </Typography>

        <Box sx={{ display: 'flex', gap: 2 }}>
          <TextField
            fullWidth
            size="small"
            label="Graduation Year (YYYY)"
            value={graduationDate}
            onChange={(e) => setGraduationDate(e.target.value)}
            placeholder="2024"
            sx={fieldStyle}
          />
          <TextField
            fullWidth
            size="small"
            label="GPA"
            value={gpa}
            onChange={(e) => setGpa(e.target.value)}
            placeholder="3.8 / 4.0"
            sx={fieldStyle}
          />
        </Box>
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
          disabled={!institution.trim() || !degree.trim()}
          sx={{ fontWeight: 900, fontFamily: "'JetBrains Mono'" }}
        >
          SAVE EDUCATION
        </Button>
      </Box>

      {education.id && (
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
            Remove Education
          </Button>
        </Box>
      )}
    </Box>
  );
}
