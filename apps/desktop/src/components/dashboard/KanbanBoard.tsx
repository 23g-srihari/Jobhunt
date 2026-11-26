import { useState } from 'react';
import { Box, Typography, IconButton, alpha } from '@mui/material';
import { Job, JobStatus } from '@/types/job';
import { formatRelativeTime } from '@/utils/format';

export interface KanbanCompanyGroup {
  groupKey: string;
  company: string;
  jobs: Job[];
  primaryJob: Job;
  topScore: number;
}

export interface KanbanColumn {
  id: JobStatus;
  label: string;
  color: string;
  groups: KanbanCompanyGroup[];
}

export interface KanbanBoardProps {
  isMobile: boolean;
  columns: KanbanColumn[];
  selectedColumn: string | null;
  onSelectedColumnChange: (id: string | null) => void;
  onMoveCompanyStage: (
    groupKey: string,
    company: string,
    sourceStatus: JobStatus,
    targetStatus: JobStatus
  ) => void;
  onCompanyClick: (group: KanbanCompanyGroup) => void;
}

const ACCENT = '#FF4D00';
const BORDER_SUBTLE = 'rgba(255, 255, 255, 0.08)';
const TEXT_MUTED = '#666666';

export function KanbanBoard({
  isMobile,
  columns,
  selectedColumn,
  onSelectedColumnChange,
  onMoveCompanyStage,
  onCompanyClick,
}: KanbanBoardProps) {
  const [draggingKey, setDraggingKey] = useState<string | null>(null);
  const [dragOverColumnId, setDragOverColumnId] = useState<JobStatus | null>(null);

  const activeColumn = selectedColumn
    ? columns.find((c) => c.id === selectedColumn) || null
    : null;
  const activeColumnGroups = activeColumn?.groups || [];

  if (isMobile) {
    return (
      <Box sx={{ width: '100%', minWidth: 0 }}>
        <Box
          sx={{
            mb: 2.5,
            display: 'grid',
            gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
            gap: 1,
          }}
        >
          {columns.map((col) => {
            const active = selectedColumn === col.id;
            return (
              <Box
                key={col.id}
                onClick={() => onSelectedColumnChange(active ? null : col.id)}
                sx={{
                  px: 1.5,
                  py: 1,
                  minWidth: 0,
                  backgroundColor: active ? ACCENT : 'transparent',
                  border: '1px solid',
                  borderColor: active ? ACCENT : BORDER_SUBTLE,
                  color: active ? '#000000' : TEXT_MUTED,
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: '0.68rem',
                  fontWeight: 600,
                  letterSpacing: '0.08em',
                  cursor: 'pointer',
                  '&:hover': { borderColor: ACCENT },
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 1,
                }}
              >
                <Box
                  component="span"
                  sx={{
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {col.label.toUpperCase()}
                </Box>
                <Box
                  sx={{
                    width: '18px',
                    height: '18px',
                    flexShrink: 0,
                    backgroundColor: active ? '#000000' : '#262626',
                    color: active ? '#FFFFFF' : '#AAAAAA',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontSize: '0.6rem',
                    fontWeight: 700,
                  }}
                >
                  {col.groups.length}
                </Box>
              </Box>
            );
          })}
        </Box>

        {selectedColumn && activeColumn && (
          <Box sx={{ mb: 2 }}>
            <Box
              sx={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                mb: 2,
                pb: 1.5,
                borderBottom: `1px solid ${BORDER_SUBTLE}`,
              }}
            >
              <Typography
                sx={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontWeight: 600,
                  fontSize: '0.8rem',
                  letterSpacing: '0.1em',
                  color: '#FFFFFF',
                }}
              >
                {activeColumn.label.toUpperCase()}
              </Typography>
              <IconButton
                size="small"
                onClick={() => onSelectedColumnChange(null)}
                sx={{ color: TEXT_MUTED }}
              >
                ×
              </IconButton>
            </Box>
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
              {activeColumnGroups.length === 0 ? (
                <Box sx={{ p: 3, textAlign: 'center', border: `1px dashed ${BORDER_SUBTLE}` }}>
                  <Typography
                    variant="body2"
                    sx={{ color: TEXT_MUTED, fontFamily: "'JetBrains Mono', monospace", fontSize: '0.7rem' }}
                  >
                    NO COMPANIES
                  </Typography>
                </Box>
              ) : (
                activeColumnGroups.map((group) => {
                  const primary = group.primaryJob;
                  return (
                    <Box
                      key={`${selectedColumn}-${group.groupKey}`}
                      onClick={() => onCompanyClick(group)}
                      sx={{
                        p: 2,
                        backgroundColor: '#0A0A0A',
                        border: `1px solid ${BORDER_SUBTLE}`,
                        cursor: 'pointer',
                        '&:hover': { borderColor: ACCENT },
                      }}
                    >
                      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 0.75, gap: 1, minWidth: 0 }}>
                        <Typography
                          sx={{
                            fontWeight: 700,
                            flex: 1,
                            minWidth: 0,
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                            fontSize: '0.82rem',
                            color: '#FFFFFF',
                          }}
                        >
                          {group.company.toUpperCase()}
                        </Typography>
                        <Box
                          sx={{
                            px: 1,
                            py: 0.25,
                            flexShrink: 0,
                            backgroundColor: alpha(activeColumn.color, 0.15),
                            border: '1px solid',
                            borderColor: alpha(activeColumn.color, 0.45),
                            color: activeColumn.color,
                            fontSize: '0.62rem',
                            fontFamily: "'JetBrains Mono', monospace",
                            fontWeight: 700,
                          }}
                        >
                          {group.jobs.length} {group.jobs.length === 1 ? 'ROLE' : 'ROLES'}
                        </Box>
                      </Box>
                      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1, minWidth: 0 }}>
                        <Typography
                          variant="caption"
                          sx={{
                            color: '#888888',
                            fontSize: '0.68rem',
                            fontFamily: "'JetBrains Mono', monospace",
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {primary.location ? `LOC:${primary.location.split(',')[0].toUpperCase()}` : ''}
                        </Typography>
                        <Typography
                          variant="caption"
                          sx={{
                            color: 'rgba(255,255,255,0.35)',
                            fontSize: '0.62rem',
                            fontFamily: "'JetBrains Mono', monospace",
                            flexShrink: 0,
                          }}
                        >
                          {formatRelativeTime(
                            primary.appliedDate || primary.createdAt || primary.postedDate || new Date().toISOString()
                          ).toUpperCase()}
                        </Typography>
                      </Box>
                    </Box>
                  );
                })
              )}
            </Box>
          </Box>
        )}
      </Box>
    );
  }

  return (
    <Box
      sx={{
        display: 'grid',
        gridTemplateColumns: 'repeat(4, minmax(0, 1fr))',
        gap: 1.5,
        width: '100%',
        minWidth: 0,
        pb: 2,
      }}
    >
      {columns.map((column) => {
        const isDragOver = dragOverColumnId === column.id;
        return (
          <Box
            key={column.id}
            onDragOver={(e) => {
              e.preventDefault();
              if (dragOverColumnId !== column.id) {
                setDragOverColumnId(column.id);
              }
            }}
            onDragLeave={() => {
              if (dragOverColumnId === column.id) {
                setDragOverColumnId(null);
              }
            }}
            onDrop={(e) => {
              e.preventDefault();
              const groupKey = e.dataTransfer.getData('application/x-group-key');
              const companyName = e.dataTransfer.getData('application/x-company-name');
              const sourceColId = e.dataTransfer.getData('application/x-source-col') as JobStatus;
              setDragOverColumnId(null);
              setDraggingKey(null);
              if (groupKey && sourceColId && sourceColId !== column.id) {
                onMoveCompanyStage(groupKey, companyName, sourceColId, column.id);
              }
            }}
            sx={{
              minWidth: 0,
              transition: 'all 0.2s ease',
              opacity: isDragOver ? 0.95 : 1,
            }}
          >
            {/* Column Header */}
            <Box
              sx={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                mb: 1,
                pb: 0.5,
                borderBottom: '1.5px solid',
                borderColor: alpha(column.color, 0.6),
                minWidth: 0,
              }}
            >
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, minWidth: 0 }}>
                <Typography
                  sx={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontWeight: 900,
                    fontSize: '0.65rem',
                    letterSpacing: '0.1em',
                    color: column.color,
                    whiteSpace: 'nowrap',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                  }}
                >
                  {column.label.toUpperCase()}
                </Typography>
                <Typography
                  sx={{
                    color: TEXT_MUTED,
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: '0.6rem',
                    fontWeight: 800,
                    flexShrink: 0,
                  }}
                >
                  [{column.groups.length.toString().padStart(2, '0')}]
                </Typography>
              </Box>
            </Box>

            {/* Company Cards in Column */}
            <Box
              sx={{
                display: 'flex',
                flexDirection: 'column',
                gap: 0.75,
                minHeight: '62vh',
                p: 0.5,
                minWidth: 0,
                backgroundColor: isDragOver ? alpha(column.color, 0.04) : alpha('#fff', 0.01),
                border: '1px solid',
                borderColor: isDragOver ? alpha(column.color, 0.35) : 'rgba(255,255,255,0.03)',
                transition: 'all 0.15s ease',
              }}
            >
              {column.groups.length === 0 ? (
                <Box
                  sx={{
                    height: 80,
                    border: '1px dashed rgba(255,255,255,0.05)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  <Typography
                    sx={{
                      color: 'rgba(255,255,255,0.12)',
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: '0.55rem',
                      fontWeight: 800,
                    }}
                  >
                    EMPTY_SECTOR
                  </Typography>
                </Box>
              ) : (
                column.groups.map((group) => {
                  const cardKey = `${column.id}::${group.groupKey}`;
                  const isDragging = draggingKey === cardKey;
                  const primary = group.primaryJob;

                  return (
                    <Box
                      key={cardKey}
                      draggable
                      onDragStart={(e) => {
                        setDraggingKey(cardKey);
                        e.dataTransfer.setData('application/x-group-key', group.groupKey);
                        e.dataTransfer.setData('application/x-company-name', group.company);
                        e.dataTransfer.setData('application/x-source-col', column.id);
                        e.dataTransfer.effectAllowed = 'move';
                      }}
                      onDragEnd={() => {
                        setDraggingKey(null);
                        setDragOverColumnId(null);
                      }}
                      onClick={() => onCompanyClick(group)}
                      sx={{
                        px: 1.25,
                        py: 1,
                        minWidth: 0,
                        backgroundColor: isDragging ? '#141414' : '#080808',
                        border: '1px solid',
                        borderColor: isDragging ? column.color : 'rgba(255,255,255,0.06)',
                        cursor: isDragging ? 'grabbing' : 'grab',
                        transition: 'all 0.1s ease',
                        position: 'relative',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 0.6,
                        '&:hover': {
                          borderColor: alpha(column.color, 0.5),
                          bgcolor: '#0C0C0C',
                        },
                      }}
                    >
                      {/* TOP LINE: COMPANY & ROLE COUNT */}
                      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1, minWidth: 0 }}>
                        <Typography
                          sx={{
                            fontWeight: 900,
                            fontSize: '0.72rem',
                            color: '#fff',
                            whiteSpace: 'nowrap',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            flex: 1,
                            minWidth: 0,
                          }}
                        >
                          {group.company.toUpperCase()}
                        </Typography>
                        <Box
                          sx={{
                            px: 0.6,
                            py: 0.15,
                            bgcolor: alpha(column.color, 0.15),
                            border: `1px solid ${alpha(column.color, 0.35)}`,
                            flexShrink: 0,
                          }}
                        >
                          <Typography
                            sx={{
                              fontSize: '0.52rem',
                              fontFamily: "'JetBrains Mono', monospace",
                              fontWeight: 800,
                              color: column.color,
                              whiteSpace: 'nowrap',
                            }}
                          >
                            {group.jobs.length} {group.jobs.length === 1 ? 'ROLE' : 'ROLES'}
                          </Typography>
                        </Box>
                      </Box>

                      {/* FOOTER: TIMESTAMP, LOCATION, SOURCE */}
                      <Box
                        sx={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          gap: 1,
                          pt: 0.5,
                          borderTop: '1px solid rgba(255,255,255,0.03)',
                          minWidth: 0,
                        }}
                      >
                        <Typography
                          sx={{
                            fontSize: '0.52rem',
                            fontFamily: "'JetBrains Mono', monospace",
                            color: 'rgba(255,255,255,0.32)',
                            fontWeight: 700,
                            flexShrink: 0,
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {formatRelativeTime(
                            primary.appliedDate || primary.createdAt || primary.postedDate || new Date().toISOString()
                          ).toUpperCase()}
                        </Typography>

                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, minWidth: 0 }}>
                          {primary.location && (
                            <Typography
                              sx={{
                                fontSize: '0.52rem',
                                color: 'rgba(255,255,255,0.35)',
                                fontWeight: 800,
                                whiteSpace: 'nowrap',
                                overflow: 'hidden',
                                textOverflow: 'ellipsis',
                              }}
                            >
                              LOC:{primary.location.split(',')[0].toUpperCase()}
                            </Typography>
                          )}
                          {primary.source && (
                            <Typography
                              sx={{
                                fontSize: '0.52rem',
                                color: alpha(ACCENT, 0.8),
                                fontWeight: 900,
                                flexShrink: 0,
                                whiteSpace: 'nowrap',
                              }}
                            >
                              {primary.source.toUpperCase()}
                            </Typography>
                          )}
                        </Box>
                      </Box>
                    </Box>
                  );
                })
              )}
            </Box>
          </Box>
        );
      })}
    </Box>
  );
}
