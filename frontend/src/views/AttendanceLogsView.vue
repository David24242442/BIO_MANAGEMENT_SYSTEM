<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { api } from '@/api/client';
import StatusBadge from '@/components/StatusBadge.vue';
import { useAuthStore } from '@/stores/auth';
import type {
  DailyAttendanceRecord,
  Employee,
  RawAttendanceLog,
  RegularizationRecord,
  RegularizationType,
} from '@/types/models';
import {
  formatDateTimeShort,
  formatMinutesAsHours,
  formatTimeShort,
  punchStateLabel,
  todayIsoDate,
  verifyModeLabel,
} from '@/utils/formatters';

const auth = useAuthStore();

const activeTab = ref<'daily' | 'exceptions' | 'regularizations' | 'raw'>('daily');
const dateFrom = ref(todayIsoDate());
const dateTo = ref(todayIsoDate());
const filterEmployeeId = ref('');
const filterStatus = ref('');

const employees = ref<Employee[]>([]);
const dailyRows = ref<DailyAttendanceRecord[]>([]);
const exceptionRows = ref<DailyAttendanceRecord[]>([]);
const regularizations = ref<RegularizationRecord[]>([]);
const rawLogs = ref<RawAttendanceLog[]>([]);

const loading = ref(false);
const feedbackMsg = ref('');
const errorMsg = ref('');

// Regularization Modal State
const showRegModal = ref(false);
const regForm = reactive({
  employee_id: '',
  attendance_date: todayIsoDate(),
  regularization_type: 'MISSED_PUNCH' as RegularizationType,
  override_in_time: '',
  override_out_time: '17:00',
  excuse_mins: 120,
  reason: '',
  auto_approve: true,
});

// Overtime Approval Modal State
const otTarget = ref<DailyAttendanceRecord | null>(null);
const otApprovedMins = ref(0);
const otRemarks = ref('');

const empMap = computed(() => new Map(employees.value.map((e) => [e.id, e])));

async function loadAll(): Promise<void> {
  loading.value = true;
  errorMsg.value = '';
  try {
    const [eList, dList, exList, regList, rList] = await Promise.all([
      api.listEmployees(),
      api.listDailyAttendance({
        date_from: dateFrom.value,
        date_to: dateTo.value,
        employee_id: filterEmployeeId.value || undefined,
        status_filter: filterStatus.value || undefined,
      }),
      api.listExceptions({
        date_from: dateFrom.value,
        date_to: dateTo.value,
      }),
      api.listRegularizations(undefined, filterEmployeeId.value || undefined),
      api.listRawLogs({
        employee_id: filterEmployeeId.value || undefined,
        limit: 120,
      }),
    ]);
    employees.value = eList;
    dailyRows.value = dList;
    exceptionRows.value = exList;
    regularizations.value = regList;
    rawLogs.value = rList;
    if (!regForm.employee_id && eList.length > 0) regForm.employee_id = eList[0].id;
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to load attendance data';
  } finally {
    loading.value = false;
  }
}

async function handleRecompute(): Promise<void> {
  loading.value = true;
  errorMsg.value = '';
  try {
    const res = await api.recomputeRange({
      date_from: dateFrom.value,
      date_to: dateTo.value,
      employee_id: filterEmployeeId.value || null,
    });
    feedbackMsg.value = `Recomputed ${res.records_upserted} daily attendance sheets across ${res.employees_processed} staff.`;
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Recompute failed';
  } finally {
    loading.value = false;
  }
}

function openQuickRegularize(row?: DailyAttendanceRecord): void {
  if (row) {
    regForm.employee_id = row.employee_id;
    regForm.attendance_date = row.attendance_date;
    regForm.regularization_type = row.status === 'MISSED_OUT' ? 'MISSED_PUNCH' : row.status === 'LATE' ? 'SHORT_PERMISSION' : 'OFFICIAL_DUTY';
  }
  regForm.reason = '';
  showRegModal.value = true;
}

async function submitRegularization(): Promise<void> {
  errorMsg.value = '';
  try {
    const overrideInIso =
      regForm.regularization_type === 'MISSED_PUNCH' && regForm.override_in_time
        ? `${regForm.attendance_date}T${regForm.override_in_time}:00Z`
        : null;
    const overrideOutIso =
      regForm.regularization_type === 'MISSED_PUNCH' && regForm.override_out_time
        ? `${regForm.attendance_date}T${regForm.override_out_time}:00Z`
        : null;

    await api.createRegularization({
      employee_id: regForm.employee_id,
      attendance_date: regForm.attendance_date,
      regularization_type: regForm.regularization_type,
      override_in_at: overrideInIso,
      override_out_at: overrideOutIso,
      excuse_mins: regForm.regularization_type === 'SHORT_PERMISSION' ? regForm.excuse_mins : 0,
      reason: regForm.reason,
      auto_approve: regForm.auto_approve,
    });
    showRegModal.value = false;
    feedbackMsg.value = 'Regularization recorded (raw biometric logs preserved untouched).';
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Regularization failed';
  }
}

async function handleRegDecision(regId: string, decision: 'APPROVED' | 'REJECTED'): Promise<void> {
  errorMsg.value = '';
  try {
    await api.decideRegularization(regId, decision);
    feedbackMsg.value = `Regularization ${decision.toLowerCase()} and daily sheet updated.`;
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Decision failed';
  }
}

function openOvertimeModal(row: DailyAttendanceRecord): void {
  otTarget.value = row;
  otApprovedMins.value = row.overtime_approved_mins || row.overtime_raw_mins;
  otRemarks.value = '';
}

async function submitOvertimeApproval(): Promise<void> {
  if (!otTarget.value) return;
  errorMsg.value = '';
  try {
    await api.approveOvertime(otTarget.value.id, otApprovedMins.value, otRemarks.value || undefined);
    otTarget.value = null;
    feedbackMsg.value = 'Approved overtime saved for payroll export.';
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Overtime approval failed';
  }
}

onMounted(loadAll);
</script>

<template>
  <section aria-labelledby="attendance-heading">
    <div class="page-header">
      <div>
        <h1 id="attendance-heading">Daily Attendance, Exceptions &amp; Raw ZKTeco Ledger</h1>
        <p class="page-description">
          Inspect computed shift sheets, resolve missed check-outs or permissions, approve overtime, and audit immutable raw punches.
        </p>
      </div>

      <div class="toolbar">
        <button
          v-if="auth.canApproveWorkforce"
          id="btn-open-regularization"
          type="button"
          class="btn btn-secondary"
          @click="openQuickRegularize()"
        >
          + Regularize / Permission
        </button>
        <button
          v-if="auth.canApproveWorkforce"
          id="btn-recompute-range"
          type="button"
          class="btn btn-primary"
          :disabled="loading"
          @click="handleRecompute"
        >
          Recompute Sheets
        </button>
      </div>
    </div>

    <div v-if="errorMsg" class="alert alert-error" role="alert">{{ errorMsg }}</div>
    <div v-if="feedbackMsg" class="alert alert-success" role="status">{{ feedbackMsg }}</div>

    <!-- Filter Bar -->
    <div class="panel">
      <div class="panel-body toolbar">
        <div class="field" style="width: 150px">
          <label for="att-date-from">From Date</label>
          <input id="att-date-from" v-model="dateFrom" type="date" class="input" @change="loadAll" />
        </div>
        <div class="field" style="width: 150px">
          <label for="att-date-to">To Date</label>
          <input id="att-date-to" v-model="dateTo" type="date" class="input" @change="loadAll" />
        </div>
        <div class="field" style="width: 220px">
          <label for="att-filter-emp">Employee</label>
          <select id="att-filter-emp" v-model="filterEmployeeId" class="select" @change="loadAll">
            <option value="">All Employees</option>
            <option v-for="e in employees" :key="e.id" :value="e.id">
              {{ e.full_name }} ({{ e.employee_code }})
            </option>
          </select>
        </div>
        <div class="field" style="width: 175px">
          <label for="att-filter-status">Status</label>
          <select id="att-filter-status" v-model="filterStatus" class="select" @change="loadAll">
            <option value="">All Statuses</option>
            <option value="PRESENT">PRESENT</option>
            <option value="LATE">LATE</option>
            <option value="MISSED_OUT">MISSED_OUT</option>
            <option value="HALF_DAY">HALF_DAY</option>
            <option value="ABSENT">ABSENT</option>
            <option value="ON_LEAVE">ON_LEAVE</option>
          </select>
        </div>
      </div>
    </div>

    <!-- Sub-Navigation Tabs -->
    <div class="tab-bar" role="tablist">
      <button
        id="tab-daily-register"
        type="button"
        class="tab-btn"
        :class="{ active: activeTab === 'daily' }"
        @click="activeTab = 'daily'"
      >
        Daily Register ({{ dailyRows.length }})
      </button>
      <button
        id="tab-exception-queue"
        type="button"
        class="tab-btn"
        :class="{ active: activeTab === 'exceptions' }"
        @click="activeTab = 'exceptions'"
      >
        Morning Exception Queue ({{ exceptionRows.length }})
      </button>
      <button
        id="tab-regularizations"
        type="button"
        class="tab-btn"
        :class="{ active: activeTab === 'regularizations' }"
        @click="activeTab = 'regularizations'"
      >
        Regularizations &amp; Permissions ({{ regularizations.length }})
      </button>
      <button
        id="tab-raw-punches"
        type="button"
        class="tab-btn"
        :class="{ active: activeTab === 'raw' }"
        @click="activeTab = 'raw'"
      >
        Immutable Raw ZKTeco Logs ({{ rawLogs.length }})
      </button>
    </div>

    <!-- Tab 1 & 2: Daily Register / Exceptions -->
    <div v-if="activeTab === 'daily' || activeTab === 'exceptions'" class="panel">
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Date</th>
              <th>Employee</th>
              <th>In / Out</th>
              <th>Worked</th>
              <th>Late / Excused</th>
              <th>Overtime (Raw / Approved)</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="(activeTab === 'daily' ? dailyRows : exceptionRows).length === 0">
              <td colspan="8" style="text-align: center; padding: 2rem; color: var(--ink-muted)">
                No records found for this date range. Click "Recompute Sheets" to evaluate punches &amp; absences.
              </td>
            </tr>
            <tr v-for="row in activeTab === 'daily' ? dailyRows : exceptionRows" :key="row.id">
              <td class="mono">{{ row.attendance_date }}</td>
              <td>
                <div style="font-weight: 600">{{ empMap.get(row.employee_id)?.full_name ?? row.employee_id }}</div>
                <div style="font-size: 0.74rem; color: var(--ink-muted)">
                  {{ row.remarks || empMap.get(row.employee_id)?.employee_code }}
                </div>
              </td>
              <td class="mono">
                {{ formatTimeShort(row.first_in_at) }} &rarr; {{ formatTimeShort(row.last_out_at) }}
              </td>
              <td class="tabular">{{ formatMinutesAsHours(row.worked_mins) }}</td>
              <td class="tabular">
                <span v-if="row.late_mins > 0" style="color: var(--status-late-ink); font-weight: 600">
                  {{ row.late_mins }}m late
                </span>
                <span v-else style="color: var(--ink-muted)">0m</span>
                <span v-if="row.excused_mins > 0" class="badge badge-leave" style="margin-left: 0.35rem">
                  {{ row.excused_mins }}m excused
                </span>
              </td>
              <td class="tabular">
                {{ row.overtime_raw_mins }}m / <strong>{{ row.overtime_approved_mins }}m</strong>
                <span class="mono" style="font-size: 0.72rem; color: var(--ink-muted)">
                  ({{ (row.overtime_multiplier_x100 / 100).toFixed(1) }}x)
                </span>
              </td>
              <td>
                <StatusBadge :status="row.status" />
              </td>
              <td>
                <div class="toolbar">
                  <button
                    :id="`btn-fix-${row.id}`"
                    type="button"
                    class="btn btn-secondary btn-sm"
                    @click="openQuickRegularize(row)"
                  >
                    Regularize
                  </button>
                  <button
                    v-if="row.overtime_raw_mins > 0"
                    :id="`btn-ot-${row.id}`"
                    type="button"
                    class="btn btn-primary btn-sm"
                    @click="openOvertimeModal(row)"
                  >
                    Approve OT
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Tab 3: Regularization Requests -->
    <div v-if="activeTab === 'regularizations'" class="panel">
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Date</th>
              <th>Employee</th>
              <th>Type</th>
              <th>Adjustment Details</th>
              <th>Reason</th>
              <th>Status</th>
              <th>Decision</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="regularizations.length === 0">
              <td colspan="7" style="text-align: center; padding: 2rem; color: var(--ink-muted)">
                No regularization or short-permission requests recorded.
              </td>
            </tr>
            <tr v-for="reg in regularizations" :key="reg.id">
              <td class="mono">{{ reg.attendance_date }}</td>
              <td style="font-weight: 600">{{ empMap.get(reg.employee_id)?.full_name ?? reg.employee_id }}</td>
              <td><span class="badge badge-neutral">{{ reg.regularization_type }}</span></td>
              <td class="mono" style="font-size: 0.8rem">
                <span v-if="reg.regularization_type === 'SHORT_PERMISSION'">{{ reg.excuse_mins }}m excuse</span>
                <span v-else-if="reg.regularization_type === 'MISSED_PUNCH'">
                  In: {{ formatTimeShort(reg.override_in_at) }} / Out: {{ formatTimeShort(reg.override_out_at) }}
                </span>
                <span v-else>Full Shift Credit</span>
              </td>
              <td>{{ reg.reason }}</td>
              <td><StatusBadge :status="reg.status" /></td>
              <td>
                <div v-if="reg.status === 'PENDING' && auth.canManageOrg" class="toolbar">
                  <button
                    :id="`btn-reg-approve-${reg.id}`"
                    type="button"
                    class="btn btn-primary btn-sm"
                    @click="handleRegDecision(reg.id, 'APPROVED')"
                  >
                    Approve
                  </button>
                  <button
                    :id="`btn-reg-reject-${reg.id}`"
                    type="button"
                    class="btn btn-danger btn-sm"
                    @click="handleRegDecision(reg.id, 'REJECTED')"
                  >
                    Reject
                  </button>
                </div>
                <span v-else style="font-size: 0.76rem; color: var(--ink-muted)">Finalized</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Tab 4: Immutable Raw ZKTeco Punches -->
    <div v-if="activeTab === 'raw'" class="panel">
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Log ID</th>
              <th>Punched Timestamp</th>
              <th>ZKTeco PIN</th>
              <th>Mapped Employee</th>
              <th>Verify Mode</th>
              <th>Terminal Key</th>
              <th>Terminal SN &amp; Source</th>
              <th>Debounce Audit</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="rawLogs.length === 0">
              <td colspan="8" style="text-align: center; padding: 2rem; color: var(--ink-muted)">
                No raw biometric punches ingested yet.
              </td>
            </tr>
            <tr v-for="r in rawLogs" :key="r.id">
              <td class="mono">#{{ r.id }}</td>
              <td class="mono">{{ formatDateTimeShort(r.punched_at) }}</td>
              <td class="mono">{{ r.biometric_pin }}</td>
              <td>{{ r.employee_id ? empMap.get(r.employee_id)?.full_name ?? r.employee_id : 'Unmapped PIN' }}</td>
              <td>{{ verifyModeLabel(r.verify_mode) }}</td>
              <td>{{ punchStateLabel(r.punch_state) }}</td>
              <td class="mono" style="font-size: 0.8rem">{{ r.device_serial }} ({{ r.ingestion_source }})</td>
              <td>
                <StatusBadge
                  :status="r.is_ignored_duplicate ? 'PENDING' : 'PRESENT'"
                  :label="r.is_ignored_duplicate ? 'Debounced Duplicate' : 'Valid Primary'"
                />
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Regularization / Short Permission Modal -->
    <div v-if="showRegModal" class="modal-backdrop" role="dialog" aria-modal="true">
      <div class="modal-card">
        <div class="panel-header">
          <h2 class="panel-title">Regularize Attendance / Short Permission</h2>
          <button id="btn-close-reg-modal" type="button" class="btn btn-secondary btn-sm" @click="showRegModal = false">
            Close
          </button>
        </div>
        <form id="form-regularize" class="panel-body" @submit.prevent="submitRegularization">
          <div class="form-grid">
            <div class="field">
              <label for="reg-emp">Employee</label>
              <select id="reg-emp" v-model="regForm.employee_id" class="select" required>
                <option v-for="e in employees" :key="e.id" :value="e.id">{{ e.full_name }}</option>
              </select>
            </div>
            <div class="field">
              <label for="reg-date">Attendance Date</label>
              <input id="reg-date" v-model="regForm.attendance_date" type="date" class="input" required />
            </div>
            <div class="field" style="grid-column: 1 / -1">
              <label for="reg-type">Regularization Type</label>
              <select id="reg-type" v-model="regForm.regularization_type" class="select">
                <option value="MISSED_PUNCH">MISSED_PUNCH — Supply missing Check-In or Check-Out time</option>
                <option value="SHORT_PERMISSION">SHORT_PERMISSION — Waive approved clinic/bank excuse minutes</option>
                <option value="OFFICIAL_DUTY">OFFICIAL_DUTY — Off-site field/travel full-shift credit</option>
              </select>
            </div>

            <template v-if="regForm.regularization_type === 'MISSED_PUNCH'">
              <div class="field">
                <label for="reg-in-time">Override Check-In (Optional)</label>
                <input id="reg-in-time" v-model="regForm.override_in_time" type="time" class="input mono" />
              </div>
              <div class="field">
                <label for="reg-out-time">Override Check-Out (Optional)</label>
                <input id="reg-out-time" v-model="regForm.override_out_time" type="time" class="input mono" />
              </div>
            </template>

            <div v-if="regForm.regularization_type === 'SHORT_PERMISSION'" class="field" style="grid-column: 1 / -1">
              <label for="reg-excuse-mins">Approved Excuse Duration (Minutes)</label>
              <input id="reg-excuse-mins" v-model.number="regForm.excuse_mins" type="number" min="15" max="360" class="input" />
            </div>

            <div class="field" style="grid-column: 1 / -1">
              <label for="reg-reason">Audit Reason / Justification</label>
              <input id="reg-reason" v-model="regForm.reason" class="input" required placeholder="e.g. Power outage at reception gate / Approved clinic visit" />
            </div>
          </div>

          <div class="toolbar" style="justify-content: flex-end; margin-top: 1.25rem">
            <button id="btn-submit-reg" type="submit" class="btn btn-primary">Apply Audited Adjustment</button>
          </div>
        </form>
      </div>
    </div>

    <!-- Overtime Approval Modal -->
    <div v-if="otTarget" class="modal-backdrop" role="dialog" aria-modal="true">
      <div class="modal-card">
        <div class="panel-header">
          <h2 class="panel-title">Approve Overtime for Payroll</h2>
          <button id="btn-close-ot-modal" type="button" class="btn btn-secondary btn-sm" @click="otTarget = null">
            Close
          </button>
        </div>
        <form id="form-approve-ot" class="panel-body" @submit.prevent="submitOvertimeApproval">
          <p style="margin-top: 0; font-size: 0.85rem; color: var(--ink-secondary)">
            Raw detected overtime: <strong class="mono">{{ otTarget.overtime_raw_mins }} mins</strong> at
            <strong class="mono">{{ (otTarget.overtime_multiplier_x100 / 100).toFixed(1) }}x</strong> rate.
          </p>
          <div class="field" style="margin-bottom: 0.85rem">
            <label for="input-ot-mins">Approved Overtime Minutes</label>
            <input id="input-ot-mins" v-model.number="otApprovedMins" type="number" min="0" class="input mono" required />
          </div>
          <div class="field">
            <label for="input-ot-remarks">Approval Note</label>
            <input id="input-ot-remarks" v-model="otRemarks" class="input" placeholder="e.g. End-of-month inventory close" />
          </div>
          <div class="toolbar" style="justify-content: flex-end; margin-top: 1.2rem">
            <button id="btn-submit-ot" type="submit" class="btn btn-primary">Confirm Approved Overtime</button>
          </div>
        </form>
      </div>
    </div>
  </section>
</template>
