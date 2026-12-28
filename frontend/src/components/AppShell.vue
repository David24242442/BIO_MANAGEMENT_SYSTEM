<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue';
import { useRouter, RouterLink } from 'vue-router';
import { useAuthStore } from '@/stores/auth';
import { useLiveFeedStore } from '@/stores/liveFeed';

const auth = useAuthStore();
const liveFeed = useLiveFeedStore();
const router = useRouter();
const kioskMode = ref(false);
const localClock = ref('');
let clockTimer: number | null = null;

function tickClock(): void {
  localClock.value = new Date().toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

function handleLogout(): void {
  liveFeed.disconnect();
  auth.logout();
  router.push({ name: 'login' });
}

onMounted(async () => {
  tickClock();
  clockTimer = window.setInterval(tickClock, 1000);
  await auth.hydrateSession();
  liveFeed.connect();
});

onUnmounted(() => {
  if (clockTimer !== null) clearInterval(clockTimer);
});
</script>

<template>
  <div class="app-layout" :class="{ 'kiosk-mode': kioskMode }">
    <aside v-if="!kioskMode" class="app-sidebar" aria-label="Primary Navigation">
      <div class="brand-lockup">
        <div class="brand-mark" aria-hidden="true">ZK</div>
        <div>
          <div class="brand-title">BioTrack LAN</div>
          <div class="brand-subtitle">On-Premise Biometric HR</div>
        </div>
      </div>

      <div class="nav-section-label">Operations</div>
      <ul class="nav-list">
        <li>
          <RouterLink id="nav-live-board" to="/" class="nav-link">
            <span>Live Today Board</span>
          </RouterLink>
        </li>
        <li>
          <RouterLink id="nav-attendance-logs" to="/attendance" class="nav-link">
            <span>Attendance &amp; Exceptions</span>
          </RouterLink>
        </li>
        <li>
          <RouterLink id="nav-leaves-holidays" to="/leaves" class="nav-link">
            <span>Leaves &amp; Holidays</span>
          </RouterLink>
        </li>
      </ul>

      <div class="nav-section-label">Hardware &amp; Workforce</div>
      <ul class="nav-list">
        <li>
          <RouterLink id="nav-zk-devices" to="/devices" class="nav-link">
            <span>ZKTeco Terminals</span>
          </RouterLink>
        </li>
        <li>
          <RouterLink id="nav-employees" to="/employees" class="nav-link">
            <span>Staff &amp; Biometrics</span>
          </RouterLink>
        </li>
        <li>
          <RouterLink id="nav-shifts" to="/shifts" class="nav-link">
            <span>Shifts &amp; Rosters</span>
          </RouterLink>
        </li>
      </ul>

      <div class="nav-section-label">Payroll &amp; Governance</div>
      <ul class="nav-list">
        <li>
          <RouterLink id="nav-reports" to="/reports" class="nav-link">
            <span>Payroll &amp; Muster Roll</span>
          </RouterLink>
        </li>
        <li v-if="auth.canManageOrg">
          <RouterLink id="nav-settings" to="/settings" class="nav-link">
            <span>RBAC, Alerts &amp; Audit</span>
          </RouterLink>
        </li>
      </ul>

      <div class="sidebar-footer">
        <div v-if="auth.user" style="margin-bottom: 0.65rem">
          <div style="font-weight: 600; color: #fff">{{ auth.user.full_name }}</div>
          <div style="color: var(--ink-sidebar-muted); font-size: 0.72rem">
            {{ auth.user.role }} &middot; {{ auth.user.email }}
          </div>
        </div>
        <button
          id="btn-sidebar-logout"
          type="button"
          class="btn btn-secondary btn-sm"
          style="width: 100%"
          @click="handleLogout"
        >
          Sign Out
        </button>
      </div>
    </aside>

    <div class="app-main">
      <header class="app-topbar">
        <div class="toolbar">
          <span class="ws-indicator" role="status">
            <span class="ws-dot" :class="{ online: liveFeed.connected }"></span>
            <span>{{ liveFeed.connected ? 'ZKTeco Live Stream Connected' : 'Live Stream Reconnecting…' }}</span>
          </span>
          <span class="mono" style="font-size: 0.82rem; color: var(--ink-secondary)">
            LAN Time: {{ localClock }}
          </span>
        </div>

        <div class="toolbar">
          <button
            id="btn-toggle-kiosk"
            type="button"
            class="btn btn-secondary btn-sm"
            @click="kioskMode = !kioskMode"
          >
            {{ kioskMode ? 'Exit Reception Display' : 'Reception TV Mode' }}
          </button>
        </div>
      </header>

      <main class="page-container">
        <slot />
      </main>
    </div>
  </div>
</template>
