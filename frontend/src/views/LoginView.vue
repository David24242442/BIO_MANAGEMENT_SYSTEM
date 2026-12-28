<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/stores/auth';

const auth = useAuthStore();
const router = useRouter();

const email = ref('admin@attendance.local');
const password = ref('');
const errorMsg = ref('');

async function submitLogin(): Promise<void> {
  errorMsg.value = '';
  try {
    await auth.login(email.value.trim(), password.value);
    await router.push({ name: 'live-board' });
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Unable to sign in';
  }
}
</script>

<template>
  <main class="login-shell">
    <section class="login-card" aria-labelledby="login-heading">
      <div style="display: flex; align-items: center; gap: 0.75rem; margin-bottom: 1.25rem">
        <div class="brand-mark">ZK</div>
        <div>
          <h1 id="login-heading" style="margin: 0; font-size: 1.22rem; font-weight: 700">
            BioTrack LAN Portal
          </h1>
          <div style="font-size: 0.8rem; color: var(--ink-secondary)">
            On-Premise Biometric Attendance &amp; HR System
          </div>
        </div>
      </div>

      <div v-if="errorMsg" id="login-error-alert" class="alert alert-error" role="alert">
        {{ errorMsg }}
      </div>

      <form id="form-lan-login" style="display: flex; flex-direction: column; gap: 0.95rem" @submit.prevent="submitLogin">
        <div class="field">
          <label for="input-login-email">Work Email</label>
          <input
            id="input-login-email"
            v-model="email"
            type="email"
            class="input"
            required
            autocomplete="username"
            placeholder="admin@attendance.local"
          />
        </div>

        <div class="field">
          <label for="input-login-password">Password</label>
          <input
            id="input-login-password"
            v-model="password"
            type="password"
            class="input"
            required
            autocomplete="current-password"
            placeholder="Enter password"
          />
        </div>

        <button
          id="btn-login-submit"
          type="submit"
          class="btn btn-primary"
          style="width: 100%; margin-top: 0.35rem"
          :disabled="auth.loading"
        >
          {{ auth.loading ? 'Authenticating…' : 'Sign In to Office LAN' }}
        </button>
      </form>

      <p style="margin: 1.25rem 0 0; font-size: 0.76rem; color: var(--ink-muted); text-align: center">
        100% Local LAN Mode &middot; Works offline via XAMPP Apache httpd or Docker
      </p>
    </section>
  </main>
</template>
