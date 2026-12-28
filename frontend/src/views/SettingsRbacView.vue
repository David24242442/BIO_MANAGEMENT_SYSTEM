<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue';
import { api } from '@/api/client';
import StatusBadge from '@/components/StatusBadge.vue';
import { useAuthStore } from '@/stores/auth';
import type {
  AuditLogItem,
  Branch,
  Department,
  NotificationOutboxItem,
  UserProfile,
  UserRole,
} from '@/types/models';
import { formatDateTimeShort } from '@/utils/formatters';

const auth = useAuthStore();

const activeTab = ref<'users' | 'outbox' | 'audit'>('users');
const users = ref<UserProfile[]>([]);
const branches = ref<Branch[]>([]);
const departments = ref<Department[]>([]);
const outbox = ref<NotificationOutboxItem[]>([]);
const auditLogs = ref<AuditLogItem[]>([]);

const feedbackMsg = ref('');
const errorMsg = ref('');
const busy = ref(false);

const newUser = reactive({
  email: '',
  full_name: '',
  password: '',
  role: 'HR_ADMIN' as UserRole,
  branch_id: '',
  department_id: '',
});

const newAlert = reactive({
  channel: 'SMS' as 'EMAIL' | 'SMS' | 'WHATSAPP',
  recipient: '',
  subject: 'Daily Attendance Summary',
  body: '',
  ttl_minutes: 360,
});

async function loadAll(): Promise<void> {
  if (!auth.canManageOrg) return;
  errorMsg.value = '';
  try {
    const [uList, bList, dList, oList, aList] = await Promise.all([
      api.listUsers(),
      api.listBranches(),
      api.listDepartments(),
      api.listOutbox(),
      api.listAuditLogs(undefined, 120),
    ]);
    users.value = uList;
    branches.value = bList;
    departments.value = dList;
    outbox.value = oList;
    auditLogs.value = aList;
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to load admin settings';
  }
}

async function handleCreateUser(): Promise<void> {
  errorMsg.value = '';
  try {
    await api.createUser({
      email: newUser.email,
      full_name: newUser.full_name,
      password: newUser.password,
      role: newUser.role,
      branch_id: newUser.branch_id || null,
      department_id: newUser.department_id || null,
    });
    newUser.email = '';
    newUser.full_name = '';
    newUser.password = '';
    feedbackMsg.value = 'System user account created with scoped RBAC role.';
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to create user';
  }
}

async function handleEnqueueAlert(): Promise<void> {
  errorMsg.value = '';
  try {
    await api.enqueueNotification({
      channel: newAlert.channel,
      recipient: newAlert.recipient,
      subject: newAlert.channel === 'EMAIL' ? newAlert.subject : undefined,
      body: newAlert.body,
      ttl_minutes: newAlert.ttl_minutes,
    });
    newAlert.recipient = '';
    newAlert.body = '';
    feedbackMsg.value = 'Alert queued in offline-resilient local outbox.';
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to enqueue alert';
  }
}

async function handleDispatchNow(): Promise<void> {
  busy.value = true;
  errorMsg.value = '';
  try {
    const stats = await api.dispatchOutboxNow();
    feedbackMsg.value = `Outbox run complete: ${stats.sent} sent, ${stats.requeued} requeued (backoff), ${stats.expired} expired, ${stats.failed} failed.`;
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Dispatch failed';
  } finally {
    busy.value = false;
  }
}

onMounted(loadAll);
</script>

<template>
  <section aria-labelledby="settings-heading">
    <div class="page-header">
      <div>
        <h1 id="settings-heading">System RBAC, Notification Outbox &amp; Audit Trail</h1>
        <p class="page-description">
          Manage role-scoped admin/payroll logins, offline SMS/Email/WhatsApp alert delivery, and append-only security logs.
        </p>
      </div>
    </div>

    <div v-if="!auth.canManageOrg" class="alert alert-error">
      Only Super Admins and HR Admins can access system RBAC, notification outbox, and audit logs.
    </div>

    <template v-else>
      <div v-if="errorMsg" class="alert alert-error" role="alert">{{ errorMsg }}</div>
      <div v-if="feedbackMsg" class="alert alert-success" role="status">{{ feedbackMsg }}</div>

      <div class="tab-bar" role="tablist">
        <button id="tab-rbac-users" type="button" class="tab-btn" :class="{ active: activeTab === 'users' }" @click="activeTab = 'users'">
          RBAC Users ({{ users.length }})
        </button>
        <button id="tab-notif-outbox" type="button" class="tab-btn" :class="{ active: activeTab === 'outbox' }" @click="activeTab = 'outbox'">
          Notification Outbox ({{ outbox.length }})
        </button>
        <button id="tab-audit-trail" type="button" class="tab-btn" :class="{ active: activeTab === 'audit' }" @click="activeTab = 'audit'">
          Immutable Audit Log ({{ auditLogs.length }})
        </button>
      </div>

      <!-- Tab 1: RBAC Users -->
      <div v-if="activeTab === 'users'" class="split-grid">
        <div class="panel">
          <div class="panel-header"><h2 class="panel-title">System Users &amp; Roles</h2></div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Name &amp; Email</th>
                  <th>RBAC Role</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="u in users" :key="u.id">
                  <td>
                    <div style="font-weight: 600">{{ u.full_name }}</div>
                    <div class="mono" style="font-size: 0.74rem; color: var(--ink-muted)">{{ u.email }}</div>
                  </td>
                  <td><span class="badge badge-leave">{{ u.role }}</span></td>
                  <td><StatusBadge :status="u.is_active ? 'ONLINE' : 'OFFLINE'" :label="u.is_active ? 'Active' : 'Disabled'" /></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div v-if="auth.role === 'SUPER_ADMIN'" class="panel">
          <div class="panel-header"><h2 class="panel-title">Create Scoped User</h2></div>
          <form id="form-create-user" class="panel-body" style="display: flex; flex-direction: column; gap: 0.8rem" @submit.prevent="handleCreateUser">
            <div class="field">
              <label for="usr-name">Full Name</label>
              <input id="usr-name" v-model="newUser.full_name" class="input" required />
            </div>
            <div class="field">
              <label for="usr-email">Email Address</label>
              <input id="usr-email" v-model="newUser.email" type="email" class="input" required />
            </div>
            <div class="field">
              <label for="usr-pass">Temporary Password (8+ chars)</label>
              <input id="usr-pass" v-model="newUser.password" type="password" minlength="8" class="input" required />
            </div>
            <div class="field">
              <label for="usr-role">RBAC Role</label>
              <select id="usr-role" v-model="newUser.role" class="select">
                <option value="HR_ADMIN">HR_ADMIN (All Branches)</option>
                <option value="BRANCH_MANAGER">BRANCH_MANAGER (Branch Scoped)</option>
                <option value="DEPT_SUPERVISOR">DEPT_SUPERVISOR (Dept Scoped)</option>
                <option value="PAYROLL_OFFICER">PAYROLL_OFFICER (Read-Only Exports)</option>
                <option value="SUPER_ADMIN">SUPER_ADMIN</option>
              </select>
            </div>
            <div class="form-grid">
              <div class="field">
                <label for="usr-branch">Branch Scope (Optional)</label>
                <select id="usr-branch" v-model="newUser.branch_id" class="select">
                  <option value="">All Branches</option>
                  <option v-for="b in branches" :key="b.id" :value="b.id">{{ b.name }}</option>
                </select>
              </div>
              <div class="field">
                <label for="usr-dept">Dept Scope (Optional)</label>
                <select id="usr-dept" v-model="newUser.department_id" class="select">
                  <option value="">All Departments</option>
                  <option v-for="d in departments" :key="d.id" :value="d.id">{{ d.name }}</option>
                </select>
              </div>
            </div>
            <button id="btn-submit-user" type="submit" class="btn btn-primary">+ Create User</button>
          </form>
        </div>
      </div>

      <!-- Tab 2: Notification Outbox -->
      <div v-if="activeTab === 'outbox'" class="split-grid">
        <div class="panel">
          <div class="panel-header">
            <h2 class="panel-title">Local Offline Outbox Queue</h2>
            <button id="btn-flush-outbox" type="button" class="btn btn-primary btn-sm" :disabled="busy" @click="handleDispatchNow">
              {{ busy ? 'Dispatching…' : 'Dispatch Due Alerts Now' }}
            </button>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Channel &amp; Recipient</th>
                  <th>Message</th>
                  <th>Attempts</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="outbox.length === 0">
                  <td colspan="4" style="text-align: center; padding: 2rem; color: var(--ink-muted)">Outbox is empty.</td>
                </tr>
                <tr v-for="item in outbox" :key="item.id">
                  <td>
                    <span class="badge badge-neutral">{{ item.channel }}</span>
                    <div class="mono" style="font-size: 0.78rem; margin-top: 0.25rem">{{ item.recipient }}</div>
                  </td>
                  <td>
                    <div style="font-size: 0.82rem">{{ item.body }}</div>
                    <div v-if="item.last_error" style="font-size: 0.72rem; color: var(--status-danger-ink)">{{ item.last_error }}</div>
                  </td>
                  <td class="mono">{{ item.attempts }}/{{ item.max_attempts }}</td>
                  <td><StatusBadge :status="item.status === 'SENT' ? 'APPROVED' : item.status === 'QUEUED' ? 'PENDING' : 'REJECTED'" :label="item.status" /></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div class="panel">
          <div class="panel-header"><h2 class="panel-title">Queue Test / Manual Alert</h2></div>
          <form id="form-enqueue-alert" class="panel-body" style="display: flex; flex-direction: column; gap: 0.8rem" @submit.prevent="handleEnqueueAlert">
            <div class="field">
              <label for="alert-channel">Channel</label>
              <select id="alert-channel" v-model="newAlert.channel" class="select">
                <option value="SMS">SMS (Arkesel / Hubtel / mNotify / Twilio / GSM)</option>
                <option value="EMAIL">Email (SMTP / StartTLS)</option>
                <option value="WHATSAPP">WhatsApp Cloud API</option>
              </select>
            </div>
            <div class="field">
              <label for="alert-recipient">Recipient Phone or Email</label>
              <input id="alert-recipient" v-model="newAlert.recipient" class="input mono" required placeholder="233240000000 or hr@company.com" />
            </div>
            <div class="field">
              <label for="alert-body">Message Body</label>
              <textarea id="alert-body" v-model="newAlert.body" rows="3" class="textarea" required placeholder="Morning Summary: 42 Present, 3 Late, 1 On Leave."></textarea>
            </div>
            <button id="btn-enqueue-alert" type="submit" class="btn btn-primary">Queue in Outbox</button>
          </form>
        </div>
      </div>

      <!-- Tab 3: Audit Logs -->
      <div v-if="activeTab === 'audit'" class="panel">
        <div class="panel-header"><h2 class="panel-title">Append-Only Security &amp; HR Audit Log</h2></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Timestamp</th>
                <th>Action</th>
                <th>Entity</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="log in auditLogs" :key="log.id">
                <td class="mono">#{{ log.id }}</td>
                <td class="mono" style="font-size: 0.78rem">{{ formatDateTimeShort(log.created_at) }}</td>
                <td><span class="badge badge-neutral mono">{{ log.action }}</span></td>
                <td class="mono" style="font-size: 0.78rem">{{ log.entity_type }}</td>
                <td class="mono" style="font-size: 0.74rem; color: var(--ink-secondary)">{{ log.details_json || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </section>
</template>
