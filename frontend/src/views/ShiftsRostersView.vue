<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { api } from '@/api/client';
import { useAuthStore } from '@/stores/auth';
import type { Department, Employee, EmployeeShiftAssignment, Shift } from '@/types/models';
import { formatTimeShort, todayIsoDate } from '@/utils/formatters';

const auth = useAuthStore();

const shifts = ref<Shift[]>([]);
const departments = ref<Department[]>([]);
const employees = ref<Employee[]>([]);
const assignments = ref<EmployeeShiftAssignment[]>([]);

const showShiftModal = ref(false);
const feedbackMsg = ref('');
const errorMsg = ref('');

const newShift = reactive({
  code: '',
  name: '',
  start_time: '08:00',
  end_time: '17:00',
  crosses_midnight: false,
  work_days_mask: 'MON,TUE,WED,THU,FRI',
  grace_in_mins: 15,
  late_deduction_mode: 'FROM_SHIFT_START',
  early_out_grace_mins: 10,
  break_duration_mins: 60,
  min_overtime_mins: 30,
  overtime_approval_mode: 'REQUIRES_APPROVAL',
  half_day_min_work_mins: 240,
  full_day_min_work_mins: 450,
  is_default: false,
});

const newRoster = reactive({
  employee_id: '',
  shift_id: '',
  effective_from: todayIsoDate(),
  effective_to: '',
});

const empMap = computed(() => new Map(employees.value.map((e) => [e.id, e])));
const shiftMap = computed(() => new Map(shifts.value.map((s) => [s.id, s])));

async function loadAll(): Promise<void> {
  const [sList, dList, eList, aList] = await Promise.all([
    api.listShifts(),
    api.listDepartments(),
    api.listEmployees(),
    api.listShiftAssignments(),
  ]);
  shifts.value = sList;
  departments.value = dList;
  employees.value = eList;
  assignments.value = aList;
  if (!newRoster.employee_id && eList.length > 0) newRoster.employee_id = eList[0].id;
  if (!newRoster.shift_id && sList.length > 0) newRoster.shift_id = sList[0].id;
}

async function handleCreateShift(): Promise<void> {
  errorMsg.value = '';
  try {
    await api.createShift({ ...newShift });
    showShiftModal.value = false;
    newShift.code = '';
    newShift.name = '';
    feedbackMsg.value = 'Shift policy saved.';
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to create shift';
  }
}

async function handleDeptDefaultChange(deptId: string, shiftId: string): Promise<void> {
  errorMsg.value = '';
  try {
    await api.setDepartmentDefaultShift(deptId, shiftId || null);
    feedbackMsg.value = 'Updated department default shift.';
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to set department shift';
  }
}

async function handleAssignRoster(): Promise<void> {
  errorMsg.value = '';
  try {
    await api.assignEmployeeShift({
      employee_id: newRoster.employee_id,
      shift_id: newRoster.shift_id,
      effective_from: newRoster.effective_from,
      effective_to: newRoster.effective_to || null,
    });
    feedbackMsg.value = 'Employee shift roster assigned.';
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to assign shift roster';
  }
}

onMounted(loadAll);
</script>

<template>
  <section aria-labelledby="shifts-heading">
    <div class="page-header">
      <div>
        <h1 id="shifts-heading">Shift Policies, Grace Rules &amp; Duty Rosters</h1>
        <p class="page-description">
          Configure regular day shifts, cross-midnight security/production night shifts, grace windows, and overtime governance.
        </p>
      </div>

      <button
        v-if="auth.canManageOrg"
        id="btn-open-create-shift"
        type="button"
        class="btn btn-primary"
        @click="showShiftModal = true"
      >
        + Create Shift Policy
      </button>
    </div>

    <div v-if="errorMsg" class="alert alert-error" role="alert">{{ errorMsg }}</div>
    <div v-if="feedbackMsg" class="alert alert-success" role="status">{{ feedbackMsg }}</div>

    <!-- Shift Definitions Table -->
    <div class="panel">
      <div class="panel-header">
        <h2 class="panel-title">Configured Shift Schedules ({{ shifts.length }})</h2>
      </div>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Code &amp; Name</th>
              <th>Hours</th>
              <th>Workdays</th>
              <th>Grace &amp; Late Policy</th>
              <th>Break</th>
              <th>Overtime Rule</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="s in shifts" :key="s.id">
              <td>
                <div style="font-weight: 600">
                  {{ s.name }}
                  <span v-if="s.is_default" class="badge badge-present" style="margin-left: 0.35rem">Default</span>
                </div>
                <div class="mono" style="font-size: 0.74rem; color: var(--ink-muted)">{{ s.code }}</div>
              </td>
              <td class="mono">
                {{ formatTimeShort(String(s.start_time)) }} &ndash; {{ formatTimeShort(String(s.end_time)) }}
                <span v-if="s.crosses_midnight" class="badge badge-leave" style="margin-left: 0.3rem">+1d Night</span>
              </td>
              <td class="mono" style="font-size: 0.78rem">{{ s.work_days_mask }}</td>
              <td style="font-size: 0.82rem">
                <strong>{{ s.grace_in_mins }}m</strong> grace &middot;
                {{ s.late_deduction_mode === 'AFTER_GRACE' ? 'Deduct post-grace' : 'Deduct from start' }}
              </td>
              <td class="tabular">{{ s.break_duration_mins }}m</td>
              <td style="font-size: 0.8rem">
                Min {{ s.min_overtime_mins }}m &middot;
                <span class="badge badge-neutral">{{ s.overtime_approval_mode }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="split-grid">
      <!-- Department Default Shift Mapping -->
      <div class="panel">
        <div class="panel-header">
          <h2 class="panel-title">Department Default Shifts</h2>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Department</th>
                <th>Assigned Default Shift</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="departments.length === 0">
                <td colspan="2" style="padding: 1.5rem; text-align: center; color: var(--ink-muted)">
                  No departments created yet.
                </td>
              </tr>
              <tr v-for="dept in departments" :key="dept.id">
                <td>
                  <strong>{{ dept.name }}</strong>
                  <span class="mono" style="font-size: 0.75rem; color: var(--ink-muted); margin-left: 0.4rem">
                    ({{ dept.code }})
                  </span>
                </td>
                <td>
                  <select
                    :id="`select-dept-shift-${dept.code}`"
                    class="select"
                    :value="dept.default_shift_id || ''"
                    @change="handleDeptDefaultChange(dept.id, ($event.target as HTMLSelectElement).value)"
                  >
                    <option value="">Inherit Org Default Shift</option>
                    <option v-for="s in shifts" :key="s.id" :value="s.id">{{ s.name }}</option>
                  </select>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Individual Employee Roster Override -->
      <div class="panel">
        <div class="panel-header">
          <h2 class="panel-title">Assign Individual Employee Roster</h2>
        </div>
        <div class="panel-body">
          <form id="form-assign-roster" style="display: flex; flex-direction: column; gap: 0.85rem" @submit.prevent="handleAssignRoster">
            <div class="field">
              <label for="roster-emp">Employee</label>
              <select id="roster-emp" v-model="newRoster.employee_id" class="select" required>
                <option v-for="e in employees" :key="e.id" :value="e.id">
                  {{ e.full_name }} ({{ e.employee_code }})
                </option>
              </select>
            </div>
            <div class="field">
              <label for="roster-shift">Shift Schedule</label>
              <select id="roster-shift" v-model="newRoster.shift_id" class="select" required>
                <option v-for="s in shifts" :key="s.id" :value="s.id">{{ s.name }}</option>
              </select>
            </div>
            <div class="form-grid">
              <div class="field">
                <label for="roster-from">Effective From</label>
                <input id="roster-from" v-model="newRoster.effective_from" type="date" class="input" required />
              </div>
              <div class="field">
                <label for="roster-to">Effective To (Optional)</label>
                <input id="roster-to" v-model="newRoster.effective_to" type="date" class="input" />
              </div>
            </div>
            <button id="btn-submit-roster" type="submit" class="btn btn-primary" :disabled="employees.length === 0">
              Assign Shift Roster
            </button>
          </form>

          <div v-if="assignments.length > 0" style="margin-top: 1.25rem">
            <h3 style="font-size: 0.84rem; margin: 0 0 0.5rem">Recent Individual Overrides</h3>
            <ul style="list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 0.4rem">
              <li
                v-for="a in assignments.slice(0, 8)"
                :key="a.id"
                style="font-size: 0.8rem; padding: 0.45rem 0.65rem; background: var(--bg-subtle); border-radius: 6px"
              >
                <strong>{{ empMap.get(a.employee_id)?.full_name ?? a.employee_id }}</strong> &rarr;
                {{ shiftMap.get(a.shift_id)?.code ?? a.shift_id }}
                <span class="mono" style="color: var(--ink-secondary)">
                  ({{ a.effective_from }} .. {{ a.effective_to || 'Ongoing' }})
                </span>
              </li>
            </ul>
          </div>
        </div>
      </div>
    </div>

    <!-- Create Shift Modal -->
    <div v-if="showShiftModal" class="modal-backdrop" role="dialog" aria-modal="true">
      <div class="modal-card">
        <div class="panel-header">
          <h2 class="panel-title">Create Day or Night Shift Policy</h2>
          <button id="btn-close-shift-modal" type="button" class="btn btn-secondary btn-sm" @click="showShiftModal = false">
            Close
          </button>
        </div>
        <form id="form-create-shift" class="panel-body" @submit.prevent="handleCreateShift">
          <div class="form-grid">
            <div class="field">
              <label for="shift-code">Shift Code</label>
              <input id="shift-code" v-model="newShift.code" class="input mono" required placeholder="NIGHT-SEC" />
            </div>
            <div class="field">
              <label for="shift-name">Shift Name</label>
              <input id="shift-name" v-model="newShift.name" class="input" required placeholder="Security Night (22:00-06:00)" />
            </div>
            <div class="field">
              <label for="shift-start">Start Time (HH:MM)</label>
              <input id="shift-start" v-model="newShift.start_time" type="time" class="input mono" required />
            </div>
            <div class="field">
              <label for="shift-end">End Time (HH:MM)</label>
              <input id="shift-end" v-model="newShift.end_time" type="time" class="input mono" required />
            </div>
            <div class="field">
              <label for="shift-grace">Grace In (Minutes)</label>
              <input id="shift-grace" v-model.number="newShift.grace_in_mins" type="number" min="0" class="input" />
            </div>
            <div class="field">
              <label for="shift-late-mode">Late Deduction Policy</label>
              <select id="shift-late-mode" v-model="newShift.late_deduction_mode" class="select">
                <option value="FROM_SHIFT_START">Deduct from Shift Start</option>
                <option value="AFTER_GRACE">Deduct Only Minutes Past Grace</option>
              </select>
            </div>
            <div class="field">
              <label for="shift-break">Lunch / Break Deduction (Mins)</label>
              <input id="shift-break" v-model.number="newShift.break_duration_mins" type="number" min="0" class="input" />
            </div>
            <div class="field">
              <label for="shift-ot-mode">Overtime Governance</label>
              <select id="shift-ot-mode" v-model="newShift.overtime_approval_mode" class="select">
                <option value="REQUIRES_APPROVAL">Requires Supervisor / HR Approval</option>
                <option value="AUTO_APPROVE">Auto-Approve Past Min Threshold</option>
              </select>
            </div>
            <div class="field" style="grid-column: 1 / -1">
              <label for="shift-workdays">Scheduled Workdays (Comma-separated)</label>
              <input id="shift-workdays" v-model="newShift.work_days_mask" class="input mono" required />
            </div>
          </div>
          <div class="toolbar" style="justify-content: flex-end; margin-top: 1.25rem">
            <button id="btn-submit-shift" type="submit" class="btn btn-primary">Save Shift Policy</button>
          </div>
        </form>
      </div>
    </div>
  </section>
</template>
