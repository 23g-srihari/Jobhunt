import React, { useState, useRef } from 'react';
import {
  Box,
  Typography,
  IconButton,
  Tooltip,
  TextField,
  Button,
  useTheme,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Divider,
} from '@mui/material';
import AddIcon from '@mui/icons-material/Add';
import RemoveIcon from '@mui/icons-material/Remove';
import DeleteIcon from '@mui/icons-material/Delete';
import VisibilityIcon from '@mui/icons-material/Visibility';
import EditIcon from '@mui/icons-material/Edit';
import ArticleIcon from '@mui/icons-material/Article';
import AccessTimeIcon from '@mui/icons-material/AccessTime';
import ContentCopyIcon from '@mui/icons-material/ContentCopy';
import CheckIcon from '@mui/icons-material/Check';
import SaveIcon from '@mui/icons-material/Save';
import { alpha } from '@mui/material/styles';
import BlockCard from './BlockCard';
import ProfileEditorDrawer from './ProfileEditorDrawer';
import { ResumeSlotItem } from '@/types/profile';

interface ResumeStrategyHubProps {
  resumes: ResumeSlotItem[];
  expanded: boolean;
  onToggle: () => void;
  onUpdateResume: (slot: number, updated: Partial<ResumeSlotItem>) => void;
  onClearResume: (slot: number) => void;
  onSetPrimary?: (slot: number) => void;
}

export default function ResumeStrategyHub({
  resumes,
  expanded,
  onToggle,
  onUpdateResume,
  onClearResume,
}: ResumeStrategyHubProps) {
  const theme = useTheme();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [targetSlot, setTargetSlot] = useState<number>(1);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [previewResume, setPreviewResume] = useState<ResumeSlotItem | null>(null);

  // In-modal edit state
  const [isEditingInModal, setIsEditingInModal] = useState(false);
  const [modalEditedMarkdown, setModalEditedMarkdown] = useState('');

  // Drawer form state
  const [drawerPersona, setDrawerPersona] = useState('');
  const [drawerYears, setDrawerYears] = useState<number>(3.0);
  const [drawerMarkdown, setDrawerMarkdown] = useState('');
  const [copied, setCopied] = useState(false);

  const slots = [1, 2, 3, 4];

  const handleOpenAddDrawer = (slot: number) => {
    setTargetSlot(slot);
    setDrawerPersona('');
    setDrawerYears(3.0);
    setDrawerMarkdown('');
    setDrawerOpen(true);
  };

  const handleOpenEditDrawer = (resume: ResumeSlotItem) => {
    setTargetSlot(resume.slot);
    setDrawerPersona(resume.customName);
    setDrawerYears(resume.yearsOfExperience);
    setDrawerMarkdown(resume.rawMarkdown || '');
    setDrawerOpen(true);
  };

  const handleSaveDrawer = () => {
    onUpdateResume(targetSlot, {
      customName: drawerPersona.trim() || `Resume ${targetSlot}`,
      yearsOfExperience: drawerYears,
      rawMarkdown: drawerMarkdown,
      isConfigured: Boolean(drawerMarkdown.trim()),
      fileName: drawerMarkdown.trim() ? `resume_${targetSlot}.md` : undefined,
      updatedAt: new Date().toISOString().split('T')[0],
    });
    setDrawerOpen(false);
  };

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = (event) => {
        const content = event.target?.result as string;
        setDrawerMarkdown(content);
        if (!drawerPersona) {
          setDrawerPersona(file.name.replace(/\.[^/.]+$/, ''));
        }
      };
      reader.readAsText(file);
    }
  };

  const handleOpenPreviewModal = (resume: ResumeSlotItem) => {
    setPreviewResume(resume);
    setModalEditedMarkdown(resume.rawMarkdown || '');
    setIsEditingInModal(false);
  };

  const handleSaveModalEdit = () => {
    if (!previewResume) return;
    onUpdateResume(previewResume.slot, {
      rawMarkdown: modalEditedMarkdown,
      isConfigured: Boolean(modalEditedMarkdown.trim()),
      updatedAt: new Date().toISOString().split('T')[0],
    });

    if (drawerOpen && targetSlot === previewResume.slot) {
      setDrawerMarkdown(modalEditedMarkdown);
    }

    setPreviewResume({
      ...previewResume,
      rawMarkdown: modalEditedMarkdown,
      isConfigured: Boolean(modalEditedMarkdown.trim()),
    });
    setIsEditingInModal(false);
  };

  const handleCopyMarkdown = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <>
      <BlockCard
        title="Resumes"
        icon={<ArticleIcon sx={{ fontSize: 18 }} />}
        expanded={expanded}
        onToggle={onToggle}
      >
        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: { xs: '1fr', md: 'repeat(2, 1fr)' },
            gap: 2.5,
          }}
        >
          {slots.map((slotNum) => {
            const resume = resumes.find((r) => r.slot === slotNum);
            const isConfigured = resume && resume.isConfigured;

            if (isConfigured && resume) {
              return (
                <Box
                  key={`slot-${slotNum}`}
                  onClick={() => handleOpenEditDrawer(resume)}
                  sx={{
                    p: 3,
                    backgroundColor: alpha(theme.palette.text.primary, 0.02),
                    border: `1px solid ${theme.palette.divider}`,
                    borderRadius: 1.5,
                    position: 'relative',
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'space-between',
                    minHeight: 180,
                    cursor: 'pointer',
                    transition: 'all 0.25s cubic-bezier(0.4, 0, 0.2, 1)',
                    '&:hover': {
                      borderColor: 'primary.main',
                      backgroundColor: alpha(theme.palette.primary.main, 0.04),
                      transform: 'translateY(-2px)',
                      boxShadow: `0 8px 24px ${alpha(theme.palette.primary.main, 0.1)}`,
                    },
                  }}
                >
                  <Box>
                    {/* Header Row: Document Logo, Resume Name & Actions */}
                    <Box
                      sx={{
                        display: 'flex',
                        alignItems: 'flex-start',
                        justifyContent: 'space-between',
                        gap: 2,
                        mb: 2,
                      }}
                    >
                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, minWidth: 0 }}>
                        <Box
                          sx={{
                            width: 38,
                            height: 38,
                            borderRadius: 1,
                            backgroundColor: alpha(theme.palette.primary.main, 0.1),
                            border: `1px solid ${alpha(theme.palette.primary.main, 0.3)}`,
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            color: 'primary.main',
                            flexShrink: 0,
                          }}
                        >
                          <ArticleIcon sx={{ fontSize: 20 }} />
                        </Box>

                        <Typography
                          variant="h6"
                          sx={{
                            fontWeight: 700,
                            color: 'text.primary',
                            fontFamily: "'Chakra Petch', sans-serif",
                            fontSize: '1.05rem',
                            lineHeight: 1.3,
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {resume.customName || 'Resume'}
                        </Typography>
                      </Box>

                      {/* Card Actions (Eye logo removed per request) */}
                      <Box
                        sx={{ display: 'flex', gap: 0.5, flexShrink: 0 }}
                        onClick={(e) => e.stopPropagation()}
                      >
                        <Tooltip title="Edit Resume">
                          <IconButton
                            size="small"
                            onClick={() => handleOpenEditDrawer(resume)}
                            sx={{
                              color: 'text.secondary',
                              '&:hover': {
                                color: 'primary.main',
                                backgroundColor: alpha(theme.palette.primary.main, 0.1),
                              },
                            }}
                          >
                            <EditIcon sx={{ fontSize: 16 }} />
                          </IconButton>
                        </Tooltip>

                        <Tooltip title="Clear Resume">
                          <IconButton
                            size="small"
                            onClick={() => onClearResume(resume.slot)}
                            sx={{
                              color: 'text.disabled',
                              '&:hover': {
                                color: 'error.main',
                                backgroundColor: alpha(theme.palette.error.main, 0.1),
                              },
                            }}
                          >
                            <DeleteIcon sx={{ fontSize: 16 }} />
                          </IconButton>
                        </Tooltip>
                      </Box>
                    </Box>
                  </Box>

                  {/* Footer: Experience */}
                  <Box
                    sx={{
                      pt: 2,
                      borderTop: `1px solid ${alpha(theme.palette.divider, 0.6)}`,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                    }}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.8 }}>
                      <AccessTimeIcon sx={{ fontSize: 15, color: '#60A5FA' }} />
                      <Typography
                        variant="body2"
                        sx={{
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: '0.85rem',
                          fontWeight: 700,
                          color: '#60A5FA',
                        }}
                      >
                        {resume.yearsOfExperience} Years Experience
                      </Typography>
                    </Box>

                    {resume.updatedAt && (
                      <Typography
                        variant="caption"
                        sx={{
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: '0.7rem',
                          color: 'text.disabled',
                        }}
                      >
                        Updated {resume.updatedAt}
                      </Typography>
                    )}
                  </Box>
                </Box>
              );
            }

            // Empty Slot Card (2x2 Grid)
            return (
              <Box
                key={`slot-${slotNum}`}
                onClick={() => handleOpenAddDrawer(slotNum)}
                sx={{
                  p: 3,
                  border: `1px dashed ${alpha(theme.palette.divider, 0.8)}`,
                  borderRadius: 1.5,
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  justifyContent: 'center',
                  minHeight: 180,
                  cursor: 'pointer',
                  transition: 'all 0.2s ease',
                  backgroundColor: 'transparent',
                  '&:hover': {
                    borderColor: 'primary.main',
                    backgroundColor: alpha(theme.palette.primary.main, 0.03),
                    transform: 'translateY(-2px)',
                  },
                }}
              >
                <Box
                  sx={{
                    width: 44,
                    height: 44,
                    borderRadius: '50%',
                    backgroundColor: alpha(theme.palette.primary.main, 0.08),
                    border: `1px solid ${alpha(theme.palette.primary.main, 0.3)}`,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    mb: 1.5,
                    color: 'primary.main',
                  }}
                >
                  <AddIcon sx={{ fontSize: 22 }} />
                </Box>
                <Typography
                  variant="body2"
                  sx={{
                    fontWeight: 700,
                    fontFamily: "'Chakra Petch', sans-serif",
                    color: 'text.primary',
                    mb: 0.5,
                  }}
                >
                  Add Resume
                </Typography>
                <Typography
                  variant="caption"
                  sx={{
                    color: 'text.disabled',
                    fontSize: '0.75rem',
                    fontFamily: "'JetBrains Mono'",
                  }}
                >
                  Click to upload markdown
                </Typography>
              </Box>
            );
          })}
        </Box>
      </BlockCard>

      {/* ProfileEditorDrawer on the Right */}
      <ProfileEditorDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title={drawerPersona ? `Edit ${drawerPersona}` : 'Add Resume'}
        section="resumes"
      >
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3.5, p: 3, pt: 1 }}>
          {/* Resume Name */}
          <Box>
            <Typography
              variant="caption"
              sx={{
                fontWeight: 700,
                color: 'text.secondary',
                fontFamily: "'JetBrains Mono'",
                display: 'block',
                mb: 1,
              }}
            >
              RESUME NAME
            </Typography>
            <TextField
              fullWidth
              size="small"
              value={drawerPersona}
              onChange={(e) => setDrawerPersona(e.target.value)}
              placeholder="e.g. Senior Python & AI Engineer"
              sx={{
                '& .MuiOutlinedInput-root': {
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.85rem',
                },
              }}
            />
          </Box>

          {/* Stepper + Direct Decimal Input for Years of Experience */}
          <Box>
            <Typography
              variant="caption"
              sx={{
                fontWeight: 700,
                color: 'text.secondary',
                fontFamily: "'JetBrains Mono'",
                display: 'block',
                mb: 1,
              }}
            >
              YEARS OF EXPERIENCE
            </Typography>

            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
              <IconButton
                onClick={() =>
                  setDrawerYears((prev) => Math.max(0, +(parseFloat(String(prev)) - 0.1).toFixed(1)))
                }
                disabled={drawerYears <= 0}
                sx={{
                  backgroundColor: alpha(theme.palette.text.primary, 0.05),
                  border: `1px solid ${theme.palette.divider}`,
                  borderRadius: 1,
                  width: 44,
                  height: 44,
                  color: 'text.primary',
                  '&:hover': {
                    backgroundColor: alpha(theme.palette.primary.main, 0.1),
                    borderColor: 'primary.main',
                  },
                }}
              >
                <RemoveIcon sx={{ fontSize: 18 }} />
              </IconButton>

              <Box
                sx={{
                  flex: 1,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  backgroundColor: alpha(theme.palette.text.primary, 0.02),
                  border: `1px solid ${theme.palette.divider}`,
                  borderRadius: 1,
                  px: 2,
                }}
              >
                <TextField
                  type="number"
                  value={drawerYears}
                  onChange={(e) => {
                    const val = parseFloat(e.target.value);
                    setDrawerYears(isNaN(val) ? 0 : val);
                  }}
                  inputProps={{
                    step: 0.1,
                    min: 0,
                    max: 30,
                    style: {
                      textAlign: 'center',
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '1.25rem',
                      fontWeight: 800,
                      color: theme.palette.primary.main,
                      padding: '8px 4px',
                    },
                  }}
                  sx={{
                    width: 90,
                    '& .MuiOutlinedInput-root': {
                      '& fieldset': { border: 'none' },
                    },
                    '& input::-webkit-outer-spin-button, & input::-webkit-inner-spin-button': {
                      WebkitAppearance: 'none',
                      margin: 0,
                    },
                    '& input[type=number]': {
                      MozAppearance: 'textfield',
                    },
                  }}
                />
                <Typography
                  sx={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.9rem',
                    color: 'text.secondary',
                    fontWeight: 600,
                  }}
                >
                  Years
                </Typography>
              </Box>

              <IconButton
                onClick={() =>
                  setDrawerYears((prev) => Math.min(30, +(parseFloat(String(prev)) + 0.1).toFixed(1)))
                }
                disabled={drawerYears >= 30}
                sx={{
                  backgroundColor: alpha(theme.palette.text.primary, 0.05),
                  border: `1px solid ${theme.palette.divider}`,
                  borderRadius: 1,
                  width: 44,
                  height: 44,
                  color: 'text.primary',
                  '&:hover': {
                    backgroundColor: alpha(theme.palette.primary.main, 0.1),
                    borderColor: 'primary.main',
                  },
                }}
              >
                <AddIcon sx={{ fontSize: 18 }} />
              </IconButton>
            </Box>
          </Box>

          {/* Resume Box: Changed to "RESUME", no left logo, right only eye icon, bottom just "Replace" */}
          <Box>
            <Typography
              variant="caption"
              sx={{
                fontWeight: 700,
                color: 'text.secondary',
                fontFamily: "'JetBrains Mono'",
                display: 'block',
                mb: 1,
              }}
            >
              RESUME
            </Typography>

            <Box
              sx={{
                p: 2.5,
                borderRadius: 1.5,
                border: `1px solid ${
                  drawerMarkdown ? theme.palette.divider : alpha(theme.palette.primary.main, 0.3)
                }`,
                backgroundColor: alpha(theme.palette.text.primary, 0.02),
                display: 'flex',
                flexDirection: 'column',
                gap: 1.5,
              }}
            >
              <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                {/* Left side: Clean resume name text (left document logo removed) */}
                <Box sx={{ minWidth: 0 }}>
                  <Typography
                    noWrap
                    variant="body2"
                    sx={{
                      fontWeight: 700,
                      color: 'text.primary',
                      fontFamily: "'Chakra Petch', sans-serif",
                      fontSize: '0.95rem',
                    }}
                  >
                    {drawerPersona.trim() || 'Resume'}
                  </Typography>
                  <Typography variant="caption" sx={{ color: 'text.secondary', display: 'block' }}>
                    {drawerMarkdown ? 'Document Ready' : 'Upload markdown file'}
                  </Typography>
                </Box>

                {/* Right side: Eye logo only */}
                {drawerMarkdown && (
                  <Tooltip title="View Resume">
                    <IconButton
                      size="small"
                      onClick={() => {
                        handleOpenPreviewModal({
                          slot: targetSlot,
                          customName: drawerPersona.trim() || `Resume ${targetSlot}`,
                          yearsOfExperience: drawerYears,
                          rawMarkdown: drawerMarkdown,
                          isConfigured: true,
                        });
                      }}
                      sx={{
                        color: 'primary.main',
                        backgroundColor: alpha(theme.palette.primary.main, 0.1),
                        border: `1px solid ${alpha(theme.palette.primary.main, 0.3)}`,
                        '&:hover': {
                          backgroundColor: alpha(theme.palette.primary.main, 0.2),
                          borderColor: 'primary.main',
                        },
                      }}
                    >
                      <VisibilityIcon sx={{ fontSize: 18 }} />
                    </IconButton>
                  </Tooltip>
                )}
              </Box>

              {/* Hidden file input */}
              <input
                type="file"
                ref={fileInputRef}
                style={{ display: 'none' }}
                accept=".md,text/markdown"
                onChange={handleFileUpload}
              />

              {/* Bottom: Just "Replace" (or "Upload"), no border, no padding */}
              <Button
                variant="text"
                onClick={() => fileInputRef.current?.click()}
                sx={{
                  color: 'primary.main',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.8rem',
                  fontWeight: 700,
                  p: 0,
                  minWidth: 0,
                  alignSelf: 'flex-start',
                  border: 'none',
                  textTransform: 'none',
                  '&:hover': {
                    backgroundColor: 'transparent',
                    textDecoration: 'underline',
                  },
                }}
              >
                {drawerMarkdown ? 'Replace' : 'Upload'}
              </Button>
            </Box>
          </Box>

          {/* Save Button */}
          <Button
            variant="contained"
            fullWidth
            onClick={handleSaveDrawer}
            disabled={!drawerMarkdown.trim()}
            sx={{
              py: 1.2,
              fontWeight: 700,
              fontFamily: "'JetBrains Mono'",
              backgroundColor: 'primary.main',
              color: '#050505',
              mt: 1,
              '&:hover': { backgroundColor: '#FF7533' },
            }}
          >
            Save Resume
          </Button>
        </Box>
      </ProfileEditorDrawer>

      {/* Dedicated Formatted Resume Reader & Editor Modal */}
      <Dialog
        open={Boolean(previewResume)}
        onClose={() => setPreviewResume(null)}
        maxWidth="md"
        fullWidth
        sx={{
          zIndex: (theme) => theme.zIndex.modal + 500,
        }}
        slotProps={{
          backdrop: {
            sx: {
              backgroundColor: 'rgba(0, 0, 0, 0.85)',
              backdropFilter: 'none',
            },
          },
        }}
        PaperProps={{
          sx: {
            backgroundColor: '#0F0F0F',
            border: `1px solid ${theme.palette.divider}`,
            borderRadius: 2,
            boxShadow: '0 24px 70px rgba(0, 0, 0, 0.95)',
          },
        }}
      >
        <DialogTitle
          sx={{
            fontFamily: "'Chakra Petch', sans-serif",
            fontWeight: 700,
            color: '#FFFFFF',
            borderBottom: `1px solid ${theme.palette.divider}`,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            py: 2,
            px: 3,
          }}
        >
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
            <Box
              sx={{
                width: 34,
                height: 34,
                borderRadius: 1,
                backgroundColor: alpha(theme.palette.primary.main, 0.1),
                border: `1px solid ${alpha(theme.palette.primary.main, 0.3)}`,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: 'primary.main',
              }}
            >
              <ArticleIcon sx={{ fontSize: 18 }} />
            </Box>
            <Box>
              <Typography sx={{ fontFamily: 'inherit', fontWeight: 700, fontSize: '1.15rem' }}>
                {previewResume?.customName}
              </Typography>
              <Typography
                variant="caption"
                sx={{
                  fontFamily: "'JetBrains Mono'",
                  color: isEditingInModal ? 'primary.main' : 'text.secondary',
                  fontSize: '0.75rem',
                  fontWeight: isEditingInModal ? 700 : 400,
                }}
              >
                {isEditingInModal
                  ? 'Editing Markdown Content'
                  : `${previewResume?.yearsOfExperience} Years Experience`}
              </Typography>
            </Box>
          </Box>

          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            {!isEditingInModal && (
              <Button
                size="small"
                startIcon={
                  copied ? <CheckIcon sx={{ fontSize: 16 }} /> : <ContentCopyIcon sx={{ fontSize: 16 }} />
                }
                onClick={() => handleCopyMarkdown(previewResume?.rawMarkdown || '')}
                sx={{
                  fontFamily: "'JetBrains Mono'",
                  fontSize: '0.75rem',
                  color: copied ? '#34D399' : 'text.secondary',
                  '&:hover': { color: 'text.primary' },
                }}
              >
                {copied ? 'Copied' : 'Copy'}
              </Button>
            )}

            <IconButton
              size="small"
              onClick={() => setPreviewResume(null)}
              sx={{ color: 'text.secondary', '&:hover': { color: 'text.primary' } }}
            >
              ×
            </IconButton>
          </Box>
        </DialogTitle>

        <DialogContent
          sx={{
            p: 4,
            maxHeight: '70vh',
            overflowY: 'auto',
            '&::-webkit-scrollbar': { width: 6 },
            '&::-webkit-scrollbar-thumb': {
              backgroundColor: 'rgba(255,255,255,0.1)',
              borderRadius: 3,
            },
          }}
        >
          {isEditingInModal ? (
            <TextField
              multiline
              rows={18}
              fullWidth
              value={modalEditedMarkdown}
              onChange={(e) => setModalEditedMarkdown(e.target.value)}
              placeholder="# Enter markdown resume content..."
              sx={{
                '& .MuiOutlinedInput-root': {
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.85rem',
                  lineHeight: 1.6,
                  color: '#FFFFFF',
                  backgroundColor: alpha('#000000', 0.4),
                  '& fieldset': { borderColor: alpha(theme.palette.primary.main, 0.4) },
                  '&:hover fieldset': { borderColor: theme.palette.primary.main },
                  '&.Mui-focused fieldset': { borderColor: theme.palette.primary.main },
                },
              }}
            />
          ) : (
            <FormattedResumeView markdown={previewResume?.rawMarkdown || ''} />
          )}
        </DialogContent>

        <DialogActions sx={{ p: 2, px: 3, borderTop: `1px solid ${theme.palette.divider}` }}>
          {isEditingInModal ? (
            <>
              <Button
                onClick={() => {
                  setModalEditedMarkdown(previewResume?.rawMarkdown || '');
                  setIsEditingInModal(false);
                }}
                sx={{ fontFamily: "'JetBrains Mono'", color: 'text.secondary' }}
              >
                Cancel
              </Button>
              <Button
                variant="contained"
                startIcon={<SaveIcon sx={{ fontSize: 16 }} />}
                onClick={handleSaveModalEdit}
                sx={{
                  fontFamily: "'JetBrains Mono'",
                  fontWeight: 700,
                  backgroundColor: 'primary.main',
                  color: '#050505',
                  '&:hover': { backgroundColor: '#FF7533' },
                }}
              >
                Save
              </Button>
            </>
          ) : (
            <>
              <Button
                onClick={() => setPreviewResume(null)}
                sx={{ fontFamily: "'JetBrains Mono'", color: 'text.secondary' }}
              >
                Close
              </Button>
              <Button
                variant="contained"
                startIcon={<EditIcon sx={{ fontSize: 16 }} />}
                onClick={() => {
                  setModalEditedMarkdown(previewResume?.rawMarkdown || '');
                  setIsEditingInModal(true);
                }}
                sx={{
                  fontFamily: "'JetBrains Mono'",
                  fontWeight: 700,
                  backgroundColor: 'primary.main',
                  color: '#050505',
                  '&:hover': { backgroundColor: '#FF7533' },
                }}
              >
                Edit
              </Button>
            </>
          )}
        </DialogActions>
      </Dialog>
    </>
  );
}

/**
 * Clean Formatted Resume Reader Component
 * Renders structured markdown headings, bullet points, and sections nicely without raw syntax clutter
 */
function FormattedResumeView({ markdown }: { markdown: string }) {
  if (!markdown.trim()) {
    return (
      <Typography variant="body2" sx={{ color: 'text.disabled', fontStyle: 'italic' }}>
        No content available for this resume.
      </Typography>
    );
  }

  const lines = markdown.split('\n');

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
      {lines.map((line, index) => {
        const trimmed = line.trim();

        // Level 1 Heading
        if (trimmed.startsWith('# ')) {
          return (
            <Box key={index} sx={{ mt: index === 0 ? 0 : 2, mb: 1 }}>
              <Typography
                variant="h4"
                sx={{
                  fontFamily: "'Chakra Petch', sans-serif",
                  fontWeight: 800,
                  fontSize: '1.6rem',
                  color: '#FFFFFF',
                  letterSpacing: '0.02em',
                }}
              >
                {trimmed.replace('# ', '')}
              </Typography>
              <Divider sx={{ mt: 1, borderColor: alpha('#FF4D00', 0.4) }} />
            </Box>
          );
        }

        // Level 2 Heading
        if (trimmed.startsWith('## ')) {
          return (
            <Box key={index} sx={{ mt: 2.5, mb: 0.5 }}>
              <Typography
                variant="h6"
                sx={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontWeight: 700,
                  fontSize: '1rem',
                  color: '#FF4D00',
                  textTransform: 'uppercase',
                  letterSpacing: '0.06em',
                }}
              >
                {trimmed.replace('## ', '')}
              </Typography>
              <Divider sx={{ mt: 0.5, borderColor: 'rgba(255,255,255,0.08)' }} />
            </Box>
          );
        }

        // Level 3 Heading
        if (trimmed.startsWith('### ')) {
          return (
            <Typography
              key={index}
              sx={{
                fontFamily: "'Chakra Petch', sans-serif",
                fontWeight: 700,
                fontSize: '0.95rem',
                color: '#60A5FA',
                mt: 1.5,
              }}
            >
              {trimmed.replace('### ', '')}
            </Typography>
          );
        }

        // Bullet point
        if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
          const bulletText = trimmed.replace(/^[-*]\s+/, '');
          return (
            <Box key={index} sx={{ display: 'flex', gap: 1.5, pl: 1, py: 0.2 }}>
              <Typography sx={{ color: '#FF4D00', fontWeight: 800, lineHeight: 1.6 }}>•</Typography>
              <Typography
                sx={{
                  fontFamily: "'Inter', sans-serif",
                  fontSize: '0.9rem',
                  color: '#CCCCCC',
                  lineHeight: 1.6,
                }}
              >
                {renderFormattedInline(bulletText)}
              </Typography>
            </Box>
          );
        }

        // Empty line
        if (!trimmed) {
          return <Box key={index} sx={{ height: 4 }} />;
        }

        // Standard paragraph
        return (
          <Typography
            key={index}
            sx={{
              fontFamily: "'Inter', sans-serif",
              fontSize: '0.9rem',
              color: '#BBBBBB',
              lineHeight: 1.6,
            }}
          >
            {renderFormattedInline(trimmed)}
          </Typography>
        );
      })}
    </Box>
  );
}

function renderFormattedInline(text: string): React.ReactNode {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return (
        <strong key={i} style={{ color: '#FFFFFF', fontWeight: 700 }}>
          {part.slice(2, -2)}
        </strong>
      );
    }
    return part;
  });
}
