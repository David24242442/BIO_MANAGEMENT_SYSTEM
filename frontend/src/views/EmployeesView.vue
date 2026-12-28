<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { api } from '@/api/client';
import StatusBadge from '@/components/StatusBadge.vue';
import { useAuthStore } from '@/stores/auth';
import type { BiometricTemplateMeta, Branch, Department, Device, Employee } from '@/types/models';
import { fingerIndexLabel, formatDateTimeShort, todayIsoDate } from '@/utils/formatters';

const auth = useAuthStore();

const branches = ref<Branch[]>([]);
const departments = ref<Department[]>([]);
const devices = ref<Device[]>([]);
const employees = ref<Employee[]>([]);

const filterBranchId = ref('');
const filterDeptId = ref('');
const searchQuery = ref('');
const feedbackMsg = ref('');
const errorMsg = ref('');

const showEmpModal = ref(false);
const showOrgModal = ref(false);
const biometricEmp = ref<Employee | null>(null);
const empTemplates = ref<BiometricTemplateMeta[]>([]);
const targetSyncDeviceId = ref('');
const syncBusy = ref(false);

const newBranch = reactive({ code: '', name: '', location: '', timezone: 'Africa/Accra' });
const newDept = reactive({ branch_id: '', code: '', name: '' });

const newEmp = reactive({
  branch_id: '',
  department_id: '',
  employee_code: '',
  biometric_pin: 1001,
  full_name: '',
  designation: '',
  phone: '',
  email: '',
  device_privilege: 0,
  joined_on: todayIsoDate(),
});

const branchMap = computed(() => new Map(branches.value.map((b) => [b.id, b])));
const deptMap = computed(() => new Map(departments.value.map((d) => [d.id, d])));

const modalDepts = computed(() =>
  departments.value.filter((d) => !newEmp.branch_id || d.branch_id === newEmp.branch_id),
);

const filteredEmployees = computed(() => {
  const q = searchQuery.value.trim().toLowerCase();
  return employees.value.filter((e) => {
    if (filterBranchId.value && e.branch_id !== filterBranchId.value) return false;
    if (filterDeptId.value && e.department_id !== filterDeptId.value) return false;
    if (!q) return true;
    return (
      e.full_name.toLowerCase().includes(q) ||
      e.employee_code.toLowerCase().includes(q) ||
      String(e.biometric_pin).includes(q)
    );
  });
});

async function loadAll(): Promise<void> {
  const [bList, dList, devList, eList] = await Promise.all([
    api.listBranches(),
    api.listDepartments(),
    api.listDevices(),
    api.listEmployees(),
  ]);
  branches.value = bList;
  departments.value = dList;
  devices.value = devList;
  employees.value = eList;

  if (!newEmp.branch_id && bList.length > 0) {
    newEmp.branch_id = bList[0].id;
    newDept.branch_id = bList[0].id;
  }
  const firstDept = dList.find((d) => d.branch_id === newEmp.branch_id);
  if (firstDept) newEmp.department_id = firstDept.id;
  if (!targetSyncDeviceId.value && devList.length > 0) targetSyncDeviceId.value = devList[0].id;

  const maxPin = eList.reduce((acc, cur) => Math.max(acc, cur.biometric_pin), 1000);
  newEmp.biometric_pin = maxPin + 1;
}

async function handleCreateBranch(): Promise<void> {
  errorMsg.value = '';
  try {
    await api.createBranch(newBranch);
    newBranch.code = '';
    newBranch.name = '';
    newBranch.location = '';
    feedbackMsg.value = 'Branch created.';
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to create branch';
  }
}

async function handleCreateDept(): Promise<void> {
  errorMsg.value = '';
  try {
    await api.createDepartment(newDept);
    newDept.code = '';
    newDept.name = '';
    feedbackMsg.value = 'Department created.';
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to create department';
  }
}

async function handleCreateEmployee(): Promise<void> {
  errorMsg.value = '';
  try {
    await api.createEmployee({
      ...newEmp,
      joined_on: newEmp.joined_on || null,
    });
    showEmpModal.value = false;
    newEmp.employee_code = '';
    newEmp.full_name = '';
    newEmp.designation = '';
    feedbackMsg.value = 'Employee onboarded and historical unmapped ZKTeco PIN logs backfilled.';
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to onboard employee';
  }
}

async function openBiometricVault(emp: Employee): Promise<void> {
  biometricEmp.value = emp;
  empTemplates.value = await api.listEmployeeTemplates(emp.id);
}

async function handlePushToDevice(): Promise<void> {
  if (!biometricEmp.value || !targetSyncDeviceId.value) return;
  syncBusy.value = true;
  errorMsg.value = '';
  try {
    const res = await api.pushEmployeeToDevice(biometricEmp.value.id, targetSyncDeviceId.value);
    feedbackMsg.value = `Pushed PIN ${res.biometric_pin} and ${res.pushed_templates} encrypted VX10 template(s) to ZKTeco terminal.`;
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Push to ZKTeco failed';
  } finally {
    syncBusy.value = false;
  }
}

async function handlePullTemplates(): Promise<void> {
  if (!biometricEmp.value || !targetSyncDeviceId.value) return;
  syncBusy.value = true;
  errorMsg.value = '';
  try {
    const res = await api.pullTemplatesFromDevice(biometricEmp.value.id, targetSyncDeviceId.value);
    empTemplates.value = await api.listEmployeeTemplates(biometricEmp.value.id);
    feedbackMsg.value = `Extracted & AES-256 encrypted ${res.pulled_templates} fingerprint template(s) for PIN ${res.biometric_pin}.`;
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Pull templates failed';
  } finally {
    syncBusy.value = false;
  }
}

onMounted(loadAll);
</script>

<template>
  <section aria-labelledby="employees-heading">
    <div class="page-header">
      <div>
        <h1 id="employees-heading">Staff Directory &amp; Biometric Template Vault</h1>
        <p class="page-description">
          Map HR employee codes to ZKTeco numeric PINs and synchronize AES-256 encrypted VX10 fingerprint templates across terminals.
        </p>
      </div>

      <div class="toolbar">
        <button
          v-if="auth.canManageOrg"
          id="btn-open-org-setup"
          type="button"
          class="btn btn-secondary"
          @click="showOrgModal = true"
        >
          Branches &amp; Departments
        </button>
        <button
          v-if="auth.canApproveWorkforce"
          id="btn-open-add-employee"
          type="button"
          class="btn btn-primary"
          @click="showEmpModal = true"
        >
          + Onboard Employee
        </button>
      </div>
    </div>

    <div v-if="errorMsg" class="alert alert-error" role="alert">{{ errorMsg }}</div>
    <div v-if="feedbackMsg" class="alert alert-success" role="status">{{ feedbackMsg }}</div>

    <div class="panel">
      <div class="panel-header">
        <h2 class="panel-title">Workforce Roster ({{ filteredEmployees.length }})</h2>
        <div class="toolbar">
          <input
            id="input-search-employees"
            v-model="searchQuery"
            class="input"
            style="width: 230px"
            placeholder="Search name, code, or PIN…"
          />
          <select id="filter-emp-branch" v-model="filterBranchId" class="select" style="width: 170px">
            <option value="">All Branches</option>
            <option v-for="b in branches" :key="b.id" :value="b.id">{{ b.name }}</option>
          </select>
        </div>
      </div>

      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Employee</th>
              <th>HR Code</th>
              <th>ZKTeco PIN</th>
              <th>Branch &amp; Dept</th>
              <th>Terminal Role</th>
              <th>Status</th>
              <th>Biometric Sync</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="filteredEmployees.length === 0">
              <td colspan="7" style="text-align: center; padding: 2rem; color: var(--ink-muted)">
                No employees match the current filter. Create a Branch/Department first if setting up a new office.
              </td>
            </tr>
            <tr v-for="emp in filteredEmployees" :key="emp.id">
              <td>
                <div style="font-weight: 600">{{ emp.full_name }}</div>
                <div style="font-size: 0.75rem; color: var(--ink-muted)">{{ emp.designation || 'Staff' }}</div>
              </td>
              <td class="mono">{{ emp.employee_code }}</td>
              <td>
                <span class="badge badge-neutral mono">{{ emp.biometric_pin }}</span>
              </td>
              <td style="font-size: 0.82rem">
                <div>{{ branchMap.get(emp.branch_id)?.name ?? '—' }}</div>
                <div style="color: var(--ink-secondary)">{{ deptMap.get(emp.department_id)?.name ?? '—' }}</div>
              </td>
              <td>
                <span class="badge" :class="emp.device_privilege === 14 ? 'badge-late' : 'badge-neutral'">
                  {{ emp.device_privilege === 14 ? 'Keypad Admin (14)' : 'User (0)' }}
                </span>
              </td>
              <td><StatusBadge :status="emp.employment_status" /></td>
              <td>
                <button
                  :id="`btn-vault-${emp.biometric_pin}`"
                  type="button"
                  class="btn btn-secondary btn-sm"
                  @click="openBiometricVault(emp)"
                >
                  Fingerprints &amp; Sync
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Onboard Employee Modal -->
    <div v-if="showEmpModal" class="modal-backdrop" role="dialog" aria-modal="true">
      <div class="modal-card">
        <div class="panel-header">
          <h2 class="panel-title">Onboard Employee &amp; Assign ZKTeco PIN</h2>
          <button id="btn-close-emp-modal" type="button" class="btn btn-secondary btn-sm" @click="showEmpModal = false">
            Close
          </button>
        </div>
        <form id="form-create-employee" class="panel-body" @submit.prevent="handleCreateEmployee">
          <div class="form-grid">
            <div class="field">
              <label for="emp-branch">Branch</label>
              <select id="emp-branch" v-model="newEmp.branch_id" class="select" required>
                <option v-for="b in branches" :key="b.id" :value="b.id">{{ b.name }}</option>
              </select>
            </div>
            <div class="field">
              <label for="emp-dept">Department</label>
              <select id="emp-dept" v-model="newEmp.department_id" class="select" required>
                <option v-for="d in modalDepts" :key="d.id" :value="d.id">{{ d.name }}</option>
              </select>
            </div>
            <div class="field">
              <label for="emp-code">HR Employee Code</label>
              <input id="emp-code" v-model="newEmp.employee_code" class="input mono" required placeholder="EMP-0001" />
            </div>
            <div class="field">
              <label for="emp-pin">Numeric ZKTeco Device PIN</label>
              <input id="emp-pin" v-model.number="newEmp.biometric_pin" type="number" min="1" class="input mono" required />
            </div>
            <div class="field">
              <label for="emp-name">Full Name</label>
              <input id="emp-name" v-model="newEmp.full_name" class="input" required placeholder="Kwame Mensah" />
            </div>
            <div class="field">
              <label for="emp-role">Job Title / Designation</label>
              <input id="emp-role" v-model="newEmp.designation" class="input" placeholder="Operations Officer" />
            </div>
            <div class="field">
              <label for="emp-priv">ZKTeco Keypad Privilege</label>
              <select id="emp-priv" v-model.number="newEmp.device_privilege" class="select">
                <option :value="0">Standard Staff (0 — Cannot open device MENU)</option>
                <option :value="14">Terminal Admin (14 — Locks physical MENU)</option>
              </select>
            </div>
            <div class="field">
              <label for="emp-joined">Joined Date</label>
              <input id="emp-joined" v-model="newEmp.joined_on" type="date" class="input" />
            </div>
          </div>
          <div class="toolbar" style="justify-content: flex-end; margin-top: 1.25rem">
            <button id="btn-submit-employee" type="submit" class="btn btn-primary">Save Employee</button>
          </div>
        </form>
      </div>
    </div>

    <!-- Branches & Departments Setup Modal -->
    <div v-if="showOrgModal" class="modal-backdrop" role="dialog" aria-modal="true">
      <div class="modal-card">
        <div class="panel-header">
          <h2 class="panel-title">Branches &amp; Departments Setup</h2>
          <button id="btn-close-org-modal" type="button" class="btn btn-secondary btn-sm" @click="showOrgModal = false">
            Close
          </button>
        </div>
        <div class="panel-body" style="display: flex; flex-direction: column; gap: 1.25rem">
          <form id="form-create-branch" @submit.prevent="handleCreateBranch">
            <h3 style="margin: 0 0 0.6rem; font-size: 0.9rem">Add Office Branch</h3>
            <div class="form-grid">
              <input id="org-branch-code" v-model="newBranch.code" class="input mono" required placeholder="Code (ACC-HQ)" />
              <input id="org-branch-name" v-model="newBranch.name" class="input" required placeholder="Branch Name" />
            </div>
            <button id="btn-save-branch" type="submit" class="btn btn-primary btn-sm" style="margin-top: 0.6rem">
              + Create Branch
            </button>
          </form>

          <form id="form-create-dept" style="border-top: 1px solid var(--border-subtle); padding-top: 1rem" @submit.prevent="handleCreateDept">
            <h3 style="margin: 0 0 0.6rem; font-size: 0.9rem">Add Department</h3>
            <div class="form-grid">
              <select id="org-dept-branch" v-model="newDept.branch_id" class="select" required>
                <option v-for="b in branches" :key="b.id" :value="b.id">{{ b.name }}</option>
              </select>
              <input id="org-dept-code" v-model="newDept.code" class="input mono" required placeholder="Code (ENG)" />
              <input id="org-dept-name" v-model="newDept.name" class="input" required placeholder="Department Name" />
            </div>
            <button id="btn-save-dept" type="submit" class="btn btn-primary btn-sm" style="margin-top: 0.6rem">
              + Create Department
            </button>
          </form>
        </div>
      </div>
    </div>

    <!-- Biometric VX10 Template Vault & Multi-Terminal Sync Modal -->
    <div v-if="biometricEmp" class="modal-backdrop" role="dialog" aria-modal="true">
      <div class="modal-card">
        <div class="panel-header">
          <h2 class="panel-title">
            Biometric Vault — {{ biometricEmp.full_name }} (PIN {{ biometricEmp.biometric_pin }})
          </h2>
          <button id="btn-close-vault" type="button" class="btn btn-secondary btn-sm" @click="biometricEmp = null">
            Close
          </button>
        </div>
        <div class="panel-body">
          <p style="margin-top: 0; font-size: 0.84rem; color: var(--ink-secondary)">
            1. Push the employee PIN stub to a ZKTeco terminal.<br />
            2. Enroll 2 fingers on the physical ZKTeco sensor (<em>Menu &rarr; User Mgt &rarr; Enroll FP</em>).<br />
            3. Click <strong>Pull Enrolled Templates</strong> to back them up encrypted (`AES-256-GCM`) and clone to other doors.
          </p>

          <div class="field" style="margin-bottom: 0.9rem">
            <label for="select-vault-device">Target ZKTeco LAN Terminal</label>
            <select id="select-vault-device" v-model="targetSyncDeviceId" class="select">
              <option v-for="dev in devices" :key="dev.id" :value="dev.id">
                {{ dev.name }} ({{ dev.ip_address || dev.sync_mode }})
              </option>
            </select>
          </div>

          <div class="toolbar" style="margin-bottom: 1.15rem">
            <button
              id="btn-push-emp-zk"
              type="button"
              class="btn btn-primary btn-sm"
              :disabled="syncBusy || !targetSyncDeviceId"
              @click="handlePushToDevice"
            >
              Push User &amp; Stored Fingers to Terminal
            </button>
            <button
              id="btn-pull-emp-zk"
              type="button"
              class="btn btn-secondary btn-sm"
              :disabled="syncBusy || !targetSyncDeviceId"
              @click="handlePullTemplates"
            >
              Pull Enrolled Templates from Terminal
            </button>
          </div>

          <h3 style="font-size: 0.86rem; margin: 0 0 0.5rem">
            Stored Encrypted VX10 Templates ({{ empTemplates.length }})
          </h3>
          <div v-if="empTemplates.length === 0" style="font-size: 0.82rem; color: var(--ink-muted)">
            No fingerprint templates stored in database yet for this employee.
          </div>
          <ul v-else style="list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 0.45rem">
            <li
              v-for="tpl in empTemplates"
              :key="tpl.id"
              style="
                padding: 0.55rem 0.75rem;
                background: var(--bg-subtle);
                border-radius: 6px;
                display: flex;
                justify-content: space-between;
                font-size: 0.8rem;
              "
            >
              <strong>{{ fingerIndexLabel(tpl.finger_index) }} ({{ tpl.template_version }})</strong>
              <span class="mono" style="color: var(--ink-secondary)">
                SHA256 {{ tpl.template_hash.slice(0, 10) }}… &middot; {{ formatDateTimeShort(tpl.updated_at) }}
              </span>
            </li>
          </ul>
        </div>
      </div>
    </div>
  </section>
</template>
