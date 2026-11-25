import { useState, useRef, useEffect } from 'react';
import {
  Box,
  Typography,
  Avatar,
  IconButton,
  TextField,
  useTheme,
  alpha,
} from '@mui/material';
import EditIcon from '@mui/icons-material/Edit';
import CameraAltIcon from '@mui/icons-material/CameraAlt';
import CheckIcon from '@mui/icons-material/Check';
import CloseIcon from '@mui/icons-material/Close';
import { CandidateProfileData } from '@/types/profile';

interface ProfileHeaderProps {
  profile: CandidateProfileData;
  onUpdate: (updated: Partial<CandidateProfileData>) => void;
}

export default function ProfileHeader({ profile, onUpdate }: ProfileHeaderProps) {
  const theme = useTheme();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [isEditingName, setIsEditingName] = useState(false);
  const [tempName, setTempName] = useState(profile.fullName);

  useEffect(() => {
    if (!isEditingName) {
      setTempName(profile.fullName);
    }
  }, [profile.fullName, isEditingName]);

  const handleNameSave = () => {
    onUpdate({ fullName: tempName.trim() });
    setIsEditingName(false);
  };

  const handleCameraClick = () => {
    fileInputRef.current?.click();
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = () => {
        if (typeof reader.result === 'string') {
          onUpdate({ avatarUrl: reader.result });
        }
      };
      reader.readAsDataURL(file);
    }
  };

  return (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'flex-start',
        gap: 3,
        mb: 4,
        p: 4,
        backgroundColor: '#111111',
        border: `1px solid ${theme.palette.divider}`,
        borderRadius: 1,
        position: 'relative',
        overflow: 'hidden',
        '&::before': {
          content: '""',
          position: 'absolute',
          top: 0,
          right: 0,
          width: '180px',
          height: '180px',
          background: `radial-gradient(circle at top right, ${alpha(theme.palette.primary.main, 0.12)}, transparent)`,
          zIndex: 0,
        },
      }}
    >
      <input
        type="file"
        ref={fileInputRef}
        style={{ display: 'none' }}
        accept="image/*"
        onChange={handleFileChange}
      />

      {/* Avatar Section */}
      <Box sx={{ position: 'relative', zIndex: 1 }}>
        <Box sx={{ position: 'relative' }}>
          <Avatar
            src={profile.avatarUrl || ''}
            sx={{
              width: 100,
              height: 100,
              backgroundColor: 'primary.main',
              color: 'primary.contrastText',
              fontFamily: 'inherit',
              fontWeight: 700,
              fontSize: '2.5rem',
              border: `2px solid ${alpha(theme.palette.primary.main, 0.3)}`,
              borderRadius: 1,
            }}
          >
            {profile.fullName?.[0] || '?'}
          </Avatar>
        </Box>
        <IconButton
          size="small"
          onClick={handleCameraClick}
          sx={{
            position: 'absolute',
            bottom: -4,
            right: -4,
            backgroundColor: '#1E1E1E',
            border: `1px solid ${theme.palette.divider}`,
            color: '#FFFFFF',
            '&:hover': { backgroundColor: 'primary.main', color: 'primary.contrastText' },
            zIndex: 2,
          }}
        >
          <CameraAltIcon sx={{ fontSize: 14 }} />
        </IconButton>
      </Box>

      {/* Info Section */}
      <Box sx={{ flex: 1, zIndex: 1 }}>
        {isEditingName ? (
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
            <TextField
              value={tempName}
              onChange={(e) => setTempName(e.target.value)}
              autoFocus
              onKeyDown={(e) => e.key === 'Enter' && handleNameSave()}
              size="small"
              sx={{
                '& .MuiOutlinedInput-root': {
                  fontFamily: "'Chakra Petch', sans-serif",
                  fontSize: '1.8rem',
                  fontWeight: 700,
                  color: 'text.primary',
                  p: 0,
                  '& fieldset': { border: 'none' },
                },
              }}
            />
            <IconButton onClick={handleNameSave} sx={{ color: 'success.main' }}>
              <CheckIcon />
            </IconButton>
            <IconButton onClick={() => setIsEditingName(false)} sx={{ color: 'error.main' }}>
              <CloseIcon />
            </IconButton>
          </Box>
        ) : (
          <Box
            onClick={() => {
              setTempName(profile.fullName);
              setIsEditingName(true);
            }}
            sx={{
              display: 'flex',
              alignItems: 'center',
              gap: 1.5,
              mb: 0.5,
              cursor: 'pointer',
              '&:hover .edit-icon': { opacity: 1 },
            }}
          >
            <Typography
              variant="h2"
              sx={{
                fontSize: '2rem',
                color: 'text.primary',
                fontFamily: "'Chakra Petch', sans-serif",
                fontWeight: 700,
              }}
            >
              {profile.fullName || 'Your Name (Click to edit)'}
            </Typography>
            <EditIcon
              className="edit-icon"
              sx={{
                fontSize: 18,
                color: alpha(theme.palette.primary.main, 0.5),
                opacity: 0,
                transition: '0.2s',
              }}
            />
          </Box>
        )}

        {profile.headline && (
          <Typography variant="body1" sx={{ color: 'primary.main', fontWeight: 600, mb: 0.5 }}>
            {profile.headline}
          </Typography>
        )}

        {profile.location && (
          <Typography variant="body2" sx={{ color: 'text.secondary', letterSpacing: '0.05em' }}>
            {profile.location}
          </Typography>
        )}
      </Box>
    </Box>
  );
}
