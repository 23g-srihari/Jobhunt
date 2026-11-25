import { createContext, useContext, useState, useEffect, useCallback, ReactNode } from 'react';
import { profileService } from '@/services/profileService';

export function getInitials(name?: string): string {
  if (!name || !name.trim()) return 'OP';
  const parts = name.trim().split(/\s+/);
  if (parts.length === 1) {
    return parts[0].slice(0, 2).toUpperCase();
  }
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

interface UserProfileContextType {
  fullName: string;
  avatarUrl: string;
  initials: string;
  isLoading: boolean;
  updateUserIdentity: (name: string, avatar?: string) => void;
  refreshProfile: () => Promise<void>;
}

const UserProfileContext = createContext<UserProfileContextType | undefined>(undefined);

export const UserProfileProvider = ({ children }: { children: ReactNode }) => {
  const [fullName, setFullName] = useState<string>('');
  const [avatarUrl, setAvatarUrl] = useState<string>('');
  const [isLoading, setIsLoading] = useState<boolean>(true);

  const refreshProfile = useCallback(async () => {
    try {
      const res = await profileService.getProfile();
      if (res) {
        if (res.full_name) setFullName(res.full_name);
        if (res.avatar_url) setAvatarUrl(res.avatar_url);
      }
    } catch (err) {
      console.warn('Could not load user profile in UserProfileProvider:', err);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshProfile();
  }, [refreshProfile]);

  const updateUserIdentity = useCallback((name: string, avatar?: string) => {
    setFullName(name);
    if (avatar !== undefined) {
      setAvatarUrl(avatar);
    }
  }, []);

  const initials = getInitials(fullName);

  return (
    <UserProfileContext.Provider
      value={{
        fullName,
        avatarUrl,
        initials,
        isLoading,
        updateUserIdentity,
        refreshProfile,
      }}
    >
      {children}
    </UserProfileContext.Provider>
  );
};

export function useUserProfile(): UserProfileContextType {
  const context = useContext(UserProfileContext);
  if (!context) {
    throw new Error('useUserProfile must be used within a UserProfileProvider');
  }
  return context;
}
