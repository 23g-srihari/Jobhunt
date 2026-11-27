import { useState } from 'react';
import {
  Box,
  Typography,
  TextField,
  Button,
  Chip,
  IconButton,
  Tooltip,
  Paper,
  useTheme,
} from '@mui/material';
import { alpha } from '@mui/material/styles';
import LocationOnIcon from '@mui/icons-material/LocationOn';
import AddIcon from '@mui/icons-material/Add';
import DeleteIcon from '@mui/icons-material/Delete';
import TuneIcon from '@mui/icons-material/Tune';
import EditIcon from '@mui/icons-material/Edit';
import StarsIcon from '@mui/icons-material/Stars';
import BlockCard from './BlockCard';
import ProfileEditorDrawer from './ProfileEditorDrawer';
import { TargetRoleItem } from '@/types/profile';

interface TargetSearchRolesSectionProps {
  roles: TargetRoleItem[];
  expanded: boolean;
  onToggle: () => void;
  onRolesChange: (roles: TargetRoleItem[]) => void;
}

const MAX_SLOTS = 5;
const MAX_KEYWORDS_PER_SLOT = 5;

export default function TargetSearchRolesSection({
  roles = [],
  expanded,
  onToggle,
  onRolesChange,
}: TargetSearchRolesSectionProps) {
  const theme = useTheme();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editingRole, setEditingRole] = useState<TargetRoleItem | null>(null);
  const [editingIndex, setEditingIndex] = useState<number>(-1);

  // Drawer form state
  const [formKeywords, setFormKeywords] = useState<string[]>([]);
  const [keywordInput, setKeywordInput] = useState('');
  const [formLocation, setFormLocation] = useState('');
  const [formError, setFormError] = useState<string | null>(null);

  const handleOpenAdd = () => {
    if (roles.length >= MAX_SLOTS) return;
    setEditingRole(null);
    setEditingIndex(roles.length);
    setFormKeywords([]);
    setKeywordInput('');
    setFormLocation('');
    setFormError(null);
    setDrawerOpen(true);
  };

  const handleOpenEdit = (item: TargetRoleItem, index: number) => {
    setEditingRole(item);
    setEditingIndex(index);
    const existingKws =
      item.keywords && item.keywords.length > 0
        ? item.keywords
        : item.role
          ? item.role.split(',').map((s) => s.trim()).filter(Boolean)
          : [];
    setFormKeywords(existingKws.slice(0, MAX_KEYWORDS_PER_SLOT));
    setKeywordInput('');
    setFormLocation(item.location || (item.locations && item.locations[0]) || '');
    setFormError(null);
    setDrawerOpen(true);
  };

  const handleAddKeyword = () => {
    const trimmed = keywordInput.trim();
    if (!trimmed) return;
    const parts = trimmed.split(',').map((s) => s.trim()).filter(Boolean);
    const updated = Array.from(new Set([...formKeywords, ...parts]));
    setFormKeywords(updated.slice(0, MAX_KEYWORDS_PER_SLOT));
    setKeywordInput('');
    setFormError(null);
  };

  const handleRemoveKeyword = (indexToRemove: number) => {
    setFormKeywords(formKeywords.filter((_, idx) => idx !== indexToRemove));
  };

  const pendingKeywordCount =
    formKeywords.length +
    (keywordInput.trim() ? keywordInput.split(',').filter((s) => s.trim()).length : 0);
  const hasLocation = formLocation.trim().length > 0;
  const canSaveSlot = pendingKeywordCount > 0 && hasLocation;

  const handleSave = () => {
    let currentKws = [...formKeywords];
    if (keywordInput.trim() && currentKws.length < MAX_KEYWORDS_PER_SLOT) {
      const parts = keywordInput.trim().split(',').map((s) => s.trim()).filter(Boolean);
      currentKws = Array.from(new Set([...currentKws, ...parts])).slice(0, MAX_KEYWORDS_PER_SLOT);
    }

    const trimmedLocation = formLocation.trim();
    if (currentKws.length === 0 || !trimmedLocation) {
      setFormError('Both target location and at least 1 keyword are required.');
      return;
    }

    const primaryRole = currentKws.join(', ');
    const inferredRemote = trimmedLocation.toLowerCase().includes('remote');

    if (editingRole) {
      const updated = roles.map((r) =>
        r.id === editingRole.id
          ? {
              ...r,
              role: primaryRole,
              keywords: currentKws,
              location: trimmedLocation,
              locations: [trimmedLocation],
              isRemote: inferredRemote,
            }
          : r
      );
      onRolesChange(updated);
    } else {
      if (roles.length >= MAX_SLOTS) {
        setFormError(`Maximum ${MAX_SLOTS} Target Roles & Locations allowed.`);
        return;
      }
      const newRole: TargetRoleItem = {
        id: Date.now().toString(),
        role: primaryRole,
        keywords: currentKws,
        location: trimmedLocation,
        locations: [trimmedLocation],
        isRemote: inferredRemote,
      };
      onRolesChange([...roles, newRole]);
    }

    setFormError(null);
    setDrawerOpen(false);
  };

  const handleDeleteRole = (idToRemove: string, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    onRolesChange(roles.filter((r) => r.id !== idToRemove));
  };

  const getBentoSpan = (index: number) => {
    if (index === 0) {
      return { xs: 'span 1', md: roles.length === 1 ? 'span 6' : 'span 4' };
    }
    return { xs: 'span 1', md: 'span 2' };
  };

  const getAddCardSpan = () => {
    if (roles.length === 1) return { xs: 'span 1', md: 'span 2' };
    if (roles.length === 3) return { xs: 'span 1', md: 'span 4' };
    return { xs: 'span 1', md: 'span 2' };
  };

  return (
    <>
      <BlockCard
        title="Target Roles & Locations"
        icon={<TuneIcon sx={{ fontSize: 18 }} />}
        expanded={expanded}
        onToggle={onToggle}
        action={
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
            <Typography variant="caption" sx={{ color: 'text.disabled', fontFamily: "'JetBrains Mono'" }}>
              {roles.length}/{MAX_SLOTS} SLOTS
            </Typography>
            <Tooltip title={roles.length >= MAX_SLOTS ? 'Maximum 5 cards reached' : 'Add Target Card'}>
              <span>
                <IconButton
                  size="small"
                  disabled={roles.length >= MAX_SLOTS}
                  onClick={(e) => {
                    e.stopPropagation();
                    handleOpenAdd();
                  }}
                  sx={{
                    color: 'primary.main',
                    '&:hover': { backgroundColor: alpha(theme.palette.primary.main, 0.1) },
                    '&.Mui-disabled': { color: 'text.disabled', opacity: 0.3 },
                  }}
                >
                  <AddIcon sx={{ fontSize: 18 }} />
                </IconButton>
              </span>
            </Tooltip>
          </Box>
        }
      >
        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: { xs: '1fr', md: 'repeat(6, 1fr)' },
            gap: 2.5,
            p: 0.5,
          }}
        >
          {roles.length === 0 ? (
            <Paper
              onClick={handleOpenAdd}
              sx={{
                gridColumn: '1 / -1',
                p: { xs: 4, sm: 6 },
                border: `1px dashed ${alpha(theme.palette.primary.main, 0.45)}`,
                borderRadius: 2,
                backgroundColor: alpha(theme.palette.text.primary, 0.015),
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
                textAlign: 'center',
                cursor: 'pointer',
                transition: 'all 0.3s ease',
                '&:hover': {
                  borderColor: 'primary.main',
                  backgroundColor: alpha(theme.palette.primary.main, 0.04),
                  transform: 'translateY(-2px)',
                  boxShadow: `0 8px 30px ${alpha(theme.palette.primary.main, 0.12)}`,
                },
              }}
            >
              <Box
                sx={{
                  width: 56,
                  height: 56,
                  borderRadius: '50%',
                  backgroundColor: alpha(theme.palette.primary.main, 0.12),
                  border: `1px solid ${alpha(theme.palette.primary.main, 0.4)}`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  mb: 2,
                  color: 'primary.main',
                }}
              >
                <AddIcon sx={{ fontSize: 30 }} />
              </Box>

              <Typography
                variant="h6"
                sx={{
                  fontWeight: 800,
                  fontFamily: "'Chakra Petch', sans-serif",
                  color: '#fff',
                  letterSpacing: '0.05em',
                  mb: 0.75,
                }}
              >
                ADD YOUR KEYWORDS
              </Typography>

              <Typography
                variant="body2"
                sx={{
                  color: 'text.secondary',
                  maxWidth: 460,
                  mb: 2.5,
                  fontSize: '0.85rem',
                  lineHeight: 1.5,
                }}
              >
                No target roles or locations configured yet. Add at least 1 target card (max 5) to enable automated HUNT collection.
              </Typography>

              <Button
                variant="contained"
                onClick={(e) => {
                  e.stopPropagation();
                  handleOpenAdd();
                }}
                startIcon={<AddIcon />}
                sx={{
                  fontWeight: 800,
                  fontFamily: "'JetBrains Mono'",
                  fontSize: '0.8rem',
                  px: 3.5,
                  py: 1.1,
                  borderRadius: 1,
                  backgroundColor: 'primary.main',
                  color: '#fff',
                  '&:hover': {
                    backgroundColor: '#e04300',
                  },
                }}
              >
                ADD YOUR KEYWORDS
              </Button>
            </Paper>
          ) : (
            <>
              {roles.map((item, index) => {
                const isPrimary = index === 0;
                const displayLocation = item.location || (item.locations && item.locations[0]) || '';
                const keywordsList =
                  item.keywords && item.keywords.length > 0
                    ? item.keywords
                    : item.role
                      ? item.role.split(',').map((s) => s.trim()).filter(Boolean)
                      : [];

                return (
                  <Paper
                    key={item.id}
                    onClick={() => handleOpenEdit(item, index)}
                    sx={{
                      gridColumn: getBentoSpan(index),
                      p: 2.5,
                      minHeight: isPrimary ? 220 : 200,
                      backgroundColor: isPrimary
                        ? alpha(theme.palette.primary.main, 0.03)
                        : alpha(theme.palette.text.primary, 0.02),
                      border: `1px solid ${
                        isPrimary ? alpha(theme.palette.primary.main, 0.4) : theme.palette.divider
                      }`,
                      borderRadius: 1.5,
                      cursor: 'pointer',
                      display: 'flex',
                      flexDirection: 'column',
                      justifyContent: 'space-between',
                      transition: 'all 0.25s cubic-bezier(0.4, 0, 0.2, 1)',
                      position: 'relative',
                      overflow: 'hidden',
                      '&:hover': {
                        borderColor: 'primary.main',
                        backgroundColor: alpha(theme.palette.primary.main, 0.05),
                        transform: 'translateY(-3px)',
                        boxShadow: `0 8px 24px ${alpha(theme.palette.primary.main, 0.12)}`,
                      },
                    }}
                  >
                    <Box>
                      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                          <Chip
                            icon={
                              isPrimary ? (
                                <StarsIcon sx={{ fontSize: '13px !important', color: 'inherit !important' }} />
                              ) : undefined
                            }
                            label={isPrimary ? 'SLOT 1 • PRIMARY' : `SLOT ${index + 1}`}
                            size="small"
                            sx={{
                              height: 22,
                              fontSize: '0.65rem',
                              fontWeight: 900,
                              fontFamily: "'JetBrains Mono'",
                              backgroundColor: alpha(theme.palette.primary.main, isPrimary ? 0.2 : 0.12),
                              color: 'primary.main',
                              border: `1px solid ${alpha(theme.palette.primary.main, isPrimary ? 0.5 : 0.3)}`,
                              borderRadius: 0.75,
                              letterSpacing: '0.08em',
                            }}
                          />
                          {item.isRemote && (
                            <Chip
                              label="REMOTE"
                              size="small"
                              sx={{
                                height: 20,
                                fontSize: '0.62rem',
                                fontWeight: 800,
                                fontFamily: "'JetBrains Mono'",
                                backgroundColor: alpha('#10B981', 0.12),
                                color: '#34D399',
                                border: `1px solid ${alpha('#10B981', 0.3)}`,
                                borderRadius: 0.75,
                              }}
                            />
                          )}
                        </Box>

                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                          <Tooltip title="Edit Card">
                            <IconButton
                              size="small"
                              onClick={(e) => {
                                e.stopPropagation();
                                handleOpenEdit(item, index);
                              }}
                              sx={{ color: 'text.secondary', '&:hover': { color: 'primary.main' } }}
                            >
                              <EditIcon sx={{ fontSize: 16 }} />
                            </IconButton>
                          </Tooltip>
                          <Tooltip title="Delete Card">
                            <IconButton
                              size="small"
                              onClick={(e) => handleDeleteRole(item.id, e)}
                              sx={{ color: 'text.disabled', '&:hover': { color: 'error.main' } }}
                            >
                              <DeleteIcon sx={{ fontSize: 16 }} />
                            </IconButton>
                          </Tooltip>
                        </Box>
                      </Box>

                      {isPrimary ? (
                        <Box
                          sx={{
                            display: 'flex',
                            flexDirection: { xs: 'column', sm: 'row' },
                            gap: 3,
                            alignItems: { xs: 'flex-start', sm: 'flex-start' },
                            mb: 1,
                          }}
                        >
                          <Box sx={{ minWidth: 200, flexShrink: 0 }}>
                            <Typography
                              variant="caption"
                              sx={{
                                color: 'text.disabled',
                                fontSize: '0.66rem',
                                fontFamily: "'JetBrains Mono'",
                                letterSpacing: '0.06em',
                                display: 'block',
                                mb: 0.4,
                              }}
                            >
                              LOCATION
                            </Typography>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.8 }}>
                              <LocationOnIcon sx={{ fontSize: 18, color: '#60A5FA', flexShrink: 0 }} />
                              <Typography
                                variant="body1"
                                sx={{
                                  fontFamily: "'JetBrains Mono', monospace",
                                  fontWeight: 800,
                                  color: '#60A5FA',
                                  fontSize: '0.95rem',
                                }}
                              >
                                {displayLocation || (item.isRemote ? 'Remote' : 'Not specified')}
                              </Typography>
                            </Box>
                          </Box>

                          <Box sx={{ flex: 1 }}>
                            <Typography
                              variant="caption"
                              sx={{
                                color: 'text.disabled',
                                fontSize: '0.66rem',
                                fontFamily: "'JetBrains Mono'",
                                letterSpacing: '0.06em',
                                display: 'block',
                                mb: 0.8,
                              }}
                            >
                              TARGET KEYWORDS ({keywordsList.length}/{MAX_KEYWORDS_PER_SLOT})
                            </Typography>
                            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.8 }}>
                              {keywordsList.length > 0 ? (
                                keywordsList.map((kw, kwIdx) => (
                                  <Chip
                                    key={kwIdx}
                                    label={kw}
                                    size="small"
                                    sx={{
                                      height: 24,
                                      fontSize: '0.72rem',
                                      fontWeight: 700,
                                      fontFamily: "'JetBrains Mono'",
                                      backgroundColor: alpha(theme.palette.text.primary, 0.05),
                                      color: 'text.primary',
                                      border: `1px solid ${alpha(theme.palette.divider, 0.8)}`,
                                      borderRadius: 0.75,
                                    }}
                                  />
                                ))
                              ) : (
                                <Typography variant="caption" sx={{ color: 'text.disabled', fontStyle: 'italic' }}>
                                  No keywords added
                                </Typography>
                              )}
                            </Box>
                          </Box>
                        </Box>
                      ) : (
                        <Box sx={{ mb: 2 }}>
                          <Typography
                            variant="caption"
                            sx={{
                              color: 'text.disabled',
                              fontSize: '0.66rem',
                              fontFamily: "'JetBrains Mono'",
                              letterSpacing: '0.06em',
                              display: 'block',
                              mb: 0.4,
                            }}
                          >
                            LOCATION
                          </Typography>
                          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.8 }}>
                            <LocationOnIcon sx={{ fontSize: 17, color: '#60A5FA', flexShrink: 0 }} />
                            <Typography
                              variant="body2"
                              sx={{
                                fontFamily: "'JetBrains Mono', monospace",
                                fontWeight: 700,
                                color: '#60A5FA',
                                fontSize: '0.88rem',
                                overflow: 'hidden',
                                textOverflow: 'ellipsis',
                                whiteSpace: 'nowrap',
                              }}
                            >
                              {displayLocation || (item.isRemote ? 'Remote' : 'Not specified')}
                            </Typography>
                          </Box>
                        </Box>
                      )}
                    </Box>

                    {!isPrimary && (
                      <Box sx={{ pt: 1.5, borderTop: `1px solid ${alpha(theme.palette.divider, 0.6)}` }}>
                        <Typography
                          variant="caption"
                          sx={{
                            color: 'text.disabled',
                            fontSize: '0.66rem',
                            fontFamily: "'JetBrains Mono'",
                            letterSpacing: '0.06em',
                            display: 'block',
                            mb: 0.8,
                          }}
                        >
                          TARGET KEYWORDS ({keywordsList.length}/{MAX_KEYWORDS_PER_SLOT})
                        </Typography>

                        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.8 }}>
                          {keywordsList.length > 0 ? (
                            keywordsList.map((kw, kwIdx) => (
                              <Chip
                                key={kwIdx}
                                label={kw}
                                size="small"
                                sx={{
                                  height: 22,
                                  fontSize: '0.7rem',
                                  fontWeight: 700,
                                  fontFamily: "'JetBrains Mono'",
                                  backgroundColor: alpha(theme.palette.text.primary, 0.05),
                                  color: 'text.primary',
                                  border: `1px solid ${alpha(theme.palette.divider, 0.8)}`,
                                  borderRadius: 0.75,
                                }}
                              />
                            ))
                          ) : (
                            <Typography variant="caption" sx={{ color: 'text.disabled', fontStyle: 'italic' }}>
                              No keywords added
                            </Typography>
                          )}
                        </Box>
                      </Box>
                    )}
                  </Paper>
                );
              })}

              {roles.length < MAX_SLOTS && (
                <Paper
                  onClick={handleOpenAdd}
                  sx={{
                    gridColumn: getAddCardSpan(),
                    p: 2.5,
                    minHeight: 200,
                    border: `1px dashed ${alpha(theme.palette.divider, 0.8)}`,
                    borderRadius: 1.5,
                    backgroundColor: 'transparent',
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    justifyContent: 'center',
                    cursor: 'pointer',
                    transition: 'all 0.2s ease',
                    '&:hover': {
                      borderColor: 'primary.main',
                      backgroundColor: alpha(theme.palette.primary.main, 0.03),
                      transform: 'translateY(-2px)',
                    },
                  }}
                >
                  <Box
                    sx={{
                      width: 38,
                      height: 38,
                      borderRadius: '50%',
                      border: `1px solid ${alpha(theme.palette.primary.main, 0.4)}`,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      mb: 1.5,
                      color: 'primary.main',
                    }}
                  >
                    <AddIcon sx={{ fontSize: 20 }} />
                  </Box>
                  <Typography
                    variant="body2"
                    sx={{ fontWeight: 800, fontFamily: "'JetBrains Mono'", color: 'text.primary' }}
                  >
                    ADD TARGET CARD
                  </Typography>
                  <Typography
                    variant="caption"
                    sx={{ color: 'text.disabled', fontFamily: "'JetBrains Mono'", fontSize: '0.65rem', mt: 0.5 }}
                  >
                    {roles.length} / {MAX_SLOTS} SLOTS USED
                  </Typography>
                </Paper>
              )}
            </>
          )}
        </Box>
      </BlockCard>

      {/* Slide-out Drawer on the Side */}
      <ProfileEditorDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title={editingRole ? `Modify Slot ${editingIndex + 1}` : `New Slot (${roles.length + 1}/${MAX_SLOTS})`}
        section="target_roles"
      >
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3.5, p: 3, pt: 1 }}>
          <Box>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
              <Typography
                variant="caption"
                sx={{
                  fontWeight: 800,
                  color: 'primary.main',
                  fontFamily: "'JetBrains Mono'",
                  display: 'block',
                }}
              >
                TARGET CITY / LOCATION (REQUIRED)
              </Typography>
            </Box>
            <TextField
              fullWidth
              size="small"
              value={formLocation}
              onChange={(e) => {
                setFormLocation(e.target.value);
                setFormError(null);
              }}
              placeholder="e.g. Bengaluru, Hyderabad, or Remote"
              sx={{
                '& .MuiOutlinedInput-root': {
                  backgroundColor: alpha(theme.palette.text.primary, 0.02),
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.85rem',
                },
              }}
            />
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mt: 1, gap: 1 }}>
              <Typography variant="caption" sx={{ color: 'text.secondary', fontSize: '0.7rem' }}>
                City searches include city-based remote listings; use Remote for India-wide remote jobs.
              </Typography>
              <Chip
                label="Use Remote"
                size="small"
                clickable
                onClick={() => {
                  setFormLocation('Remote');
                  setFormError(null);
                }}
                sx={{
                  flexShrink: 0,
                  height: 22,
                  fontSize: '0.66rem',
                  fontWeight: 800,
                  fontFamily: "'JetBrains Mono'",
                  backgroundColor:
                    formLocation.trim().toLowerCase() === 'remote'
                      ? alpha('#10B981', 0.2)
                      : alpha(theme.palette.text.primary, 0.06),
                  color: formLocation.trim().toLowerCase() === 'remote' ? '#34D399' : 'text.secondary',
                  border: `1px solid ${
                    formLocation.trim().toLowerCase() === 'remote'
                      ? alpha('#10B981', 0.45)
                      : theme.palette.divider
                  }`,
                }}
              />
            </Box>
          </Box>

          <Box>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
              <Typography
                variant="caption"
                sx={{
                  fontWeight: 800,
                  color: 'primary.main',
                  fontFamily: "'JetBrains Mono'",
                  display: 'block',
                }}
              >
                TARGET KEYWORDS (MAX {MAX_KEYWORDS_PER_SLOT})
              </Typography>
              <Typography
                variant="caption"
                sx={{ color: 'text.disabled', fontFamily: "'JetBrains Mono'", fontSize: '0.7rem' }}
              >
                {formKeywords.length}/{MAX_KEYWORDS_PER_SLOT}
              </Typography>
            </Box>

            <Box sx={{ display: 'flex', gap: 1, mb: 1.5 }}>
              <TextField
                fullWidth
                size="small"
                value={keywordInput}
                disabled={formKeywords.length >= MAX_KEYWORDS_PER_SLOT}
                onChange={(e) => {
                  setKeywordInput(e.target.value);
                  setFormError(null);
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    handleAddKeyword();
                  }
                }}
                placeholder={
                  formKeywords.length >= MAX_KEYWORDS_PER_SLOT
                    ? 'Maximum keywords added'
                    : 'Type keyword & press Enter'
                }
                sx={{
                  '& .MuiOutlinedInput-root': {
                    backgroundColor: alpha(theme.palette.text.primary, 0.02),
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.85rem',
                  },
                }}
              />
              <Button
                variant="outlined"
                onClick={handleAddKeyword}
                disabled={!keywordInput.trim() || formKeywords.length >= MAX_KEYWORDS_PER_SLOT}
                sx={{
                  fontFamily: "'JetBrains Mono'",
                  fontSize: '0.75rem',
                  fontWeight: 800,
                  px: 2,
                  whiteSpace: 'nowrap',
                }}
              >
                ADD
              </Button>
            </Box>

            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, minHeight: 32 }}>
              {formKeywords.map((kw, idx) => (
                <Chip
                  key={idx}
                  label={kw}
                  size="small"
                  onDelete={() => handleRemoveKeyword(idx)}
                  sx={{
                    fontFamily: "'JetBrains Mono'",
                    fontSize: '0.75rem',
                    fontWeight: 700,
                    backgroundColor: alpha(theme.palette.primary.main, 0.1),
                    color: 'primary.main',
                    border: `1px solid ${alpha(theme.palette.primary.main, 0.3)}`,
                    borderRadius: 0.75,
                    '& .MuiChip-deleteIcon': {
                      color: 'primary.main',
                      '&:hover': { color: 'error.main' },
                    },
                  }}
                />
              ))}
              {formKeywords.length === 0 && (
                <Typography variant="caption" sx={{ color: 'text.disabled', fontStyle: 'italic', pt: 0.5 }}>
                  Add up to 5 keywords for this target location
                </Typography>
              )}
            </Box>
          </Box>

          {formError && (
            <Typography
              variant="caption"
              sx={{ color: 'error.main', fontFamily: "'JetBrains Mono'", fontWeight: 700 }}
            >
              {formError}
            </Typography>
          )}

          <Box sx={{ display: 'flex', gap: 2, mt: 2 }}>
            <Button
              fullWidth
              variant="text"
              onClick={() => setDrawerOpen(false)}
              sx={{ color: 'text.secondary', fontWeight: 700 }}
            >
              CANCEL
            </Button>
            <Button
              fullWidth
              variant="contained"
              onClick={handleSave}
              disabled={!canSaveSlot}
              sx={{ fontWeight: 900, fontFamily: "'JetBrains Mono'" }}
            >
              SAVE SLOT
            </Button>
          </Box>
        </Box>
      </ProfileEditorDrawer>
    </>
  );
}
