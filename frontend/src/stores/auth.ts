import { computed, ref } from 'vue';
import { defineStore } from 'pinia';
import { api, getStoredToken, setStoredToken } from '@/api/client';
import type { UserProfile, UserRole } from '@/types/models';

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(getStoredToken());
  const user = ref<UserProfile | null>(null);
  const loading = ref(false);

  const isAuthenticated = computed(() => Boolean(token.value));
  const role = computed<UserRole | null>(() => user.value?.role ?? null);

  const canManageOrg = computed(() =>
    role.value === 'SUPER_ADMIN' || role.value === 'HR_ADMIN',
  );

  const canApproveWorkforce = computed(() =>
    role.value === 'SUPER_ADMIN' ||
    role.value === 'HR_ADMIN' ||
    role.value === 'BRANCH_MANAGER' ||
    role.value === 'DEPT_SUPERVISOR',
  );

  async function login(email: string, password: string): Promise<void> {
    loading.value = true;
    try {
      const res = await api.login(email, password);
      token.value = res.access_token;
      setStoredToken(res.access_token);
      user.value = await api.me();
    } finally {
      loading.value = false;
    }
  }

  async function hydrateSession(): Promise<void> {
    if (!token.value || user.value) return;
    try {
      user.value = await api.me();
    } catch {
      logout();
    }
  }

  function logout(): void {
    token.value = null;
    user.value = null;
    setStoredToken(null);
  }

  return {
    token,
    user,
    loading,
    isAuthenticated,
    role,
    canManageOrg,
    canApproveWorkforce,
    login,
    hydrateSession,
    logout,
  };
});
