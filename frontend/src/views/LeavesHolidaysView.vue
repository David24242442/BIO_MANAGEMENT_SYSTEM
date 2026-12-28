<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { api } from '@/api/client';
import StatusBadge from '@/components/StatusBadge.vue';
import { useAuthStore } from '@/stores/auth';
import type { Branch, Employee, Holiday, LeaveRequest, LeaveType } from '@/types/models';
import { todayIsoDate } from '@/utils/formatters';

const auth = useAuthStore();

const employees = ref<Employee[]>([]);
const branches = ref<Branch[]>([]);
const leaveTypes = ref<LeaveType[]>([]);
const leaveRequests = ref<LeaveRequest[]>([]);
const holidays = ref<Holiday[]>([]);

const showLeaveModal = ref(false);
const feedbackMsg = ref('');
const errorMsg = ref('');

const leaveForm = reactive({
  employee_id: '',
  leave_type_id: '',
  start_date: todayIsoDate(),
  end_date: todayIsoDate(),
  is_half_day: false,
  reason: '',
});

const holidayForm = reactive({
  name: '',
  holiday_date: todayIsoDate(),
  branch_id: '',
  is_recurring_annual: true,
  overtime_multiplier_x100: 200,
});

const empMap = computed(() => new Map(employees.value.map((e) => [e.id, e])));
const ltMap = computed(() => new Map(leaveTypes.value.map((t) => [t.id, t])));
const branchMap = computed(() => new Map(branches.value.map((b) => [b.id, b])));

async function loadAll(): Promise<void> {
  const [eList, bList, ltList, reqList, hList] = await Promise.all([
    api.listEmployees(),
    api.listBranches(),
    api.listLeaveTypes(),
    api.listLeaveRequests(),
    api.listHolidays(),
  ]);
  employees.value = eList;
  branches.value = bList;
  leaveTypes.value = ltList;
  leaveRequests.value = reqList;
  holidays.value = hList;
  if (!leaveForm.employee_id && eList.length > 0) leaveForm.employee_id = eList[0].id;
  if (!leaveForm.leave_type_id && ltList.length > 0) leaveForm.leave_type_id = ltList[0].id;
}

async function handleSubmitLeave(): Promise<void> {
  errorMsg.value = '';
  try {
    await api.submitLeaveRequest({
      employee_id: leaveForm.employee_id,
      leave_type_id: leaveForm.leave_type_id,
      start_date: leaveForm.start_date,
      end_date: leaveForm.is_half_day ? leaveForm.start_date : leaveForm.end_date,
      is_half_day: leaveForm.is_half_day,
      reason: leaveForm.reason || undefined,
    });
    showLeaveModal.value = false;
    leaveForm.reason = '';
    feedbackMsg.value = 'Leave request submitted.';
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to submit leave request';
  }
}

async function handleDecideLeave(id: string, decision: 'APPROVED' | 'REJECTED'): Promise<void> {
  errorMsg.value = '';
  try {
    await api.decideLeaveRequest(id, decision);
    feedbackMsg.value = `Leave request ${decision.toLowerCase()} and daily attendance sheets recomputed.`;
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Leave decision failed';
  }
}

async function handleCreateHoliday(): Promise<void> {
  errorMsg.value = '';
  try {
    await api.createHoliday({
      name: holidayForm.name,
      holiday_date: holidayForm.holiday_date,
      branch_id: holidayForm.branch_id || null,
      is_recurring_annual: holidayForm.is_recurring_annual,
      overtime_multiplier_x100: holidayForm.overtime_multiplier_x100,
    });
    holidayForm.name = '';
    feedbackMsg.value = 'Public holiday saved and daily sheets refreshed.';
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to add holiday';
  }
}

onMounted(loadAll);
</script>

<template>
  <section aria-labelledby="leaves-heading">
    <div class="page-header">
      <div>
        <h1 id="leaves-heading">Leave Workflows &amp; Public Holiday Calendar</h1>
        <p class="page-description">
          Manage paid/unpaid employee leave approvals and national/branch public holidays with automatic `2.0x` overtime rules.
        </p>
      </div>

      <button
        v-if="auth.canApproveWorkforce"
        id="btn-open-leave-request"
        type="button"
        class="btn btn-primary"
        @click="showLeaveModal = true"
      >
        + Record Leave Request
      </button>
    </div>

    <div v-if="errorMsg" class="alert alert-error" role="alert">{{ errorMsg }}</div>
    <div v-if="feedbackMsg" class="alert alert-success" role="status">{{ feedbackMsg }}</div>

    <div class="split-grid">
      <!-- Leave Requests & Approvals -->
      <div class="panel">
        <div class="panel-header">
          <h2 class="panel-title">Leave Approval Queue ({{ leaveRequests.length }})</h2>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Employee</th>
                <th>Leave Type</th>
                <th>Dates</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="leaveRequests.length === 0">
                <td colspan="5" style="text-align: center; padding: 2rem; color: var(--ink-muted)">
                  No leave requests submitted yet.
                </td>
              </tr>
              <tr v-for="req in leaveRequests" :key="req.id">
                <td>
                  <div style="font-weight: 600">{{ empMap.get(req.employee_id)?.full_name ?? req.employee_id }}</div>
                  <div style="font-size: 0.75rem; color: var(--ink-muted)">{{ req.reason || 'No remark' }}</div>
                </td>
                <td>
                  {{ ltMap.get(req.leave_type_id)?.name ?? 'Leave' }}
                  <span v-if="req.is_half_day" class="badge badge-late">Half-Day</span>
                </td>
                <td class="mono" style="font-size: 0.8rem">{{ req.start_date }} &rarr; {{ req.end_date }}</td>
                <td><StatusBadge :status="req.status" /></td>
                <td>
                  <div v-if="req.status === 'PENDING' && auth.canApproveWorkforce" class="toolbar">
                    <button
                      :id="`btn-lv-approve-${req.id}`"
                      type="button"
                      class="btn btn-primary btn-sm"
                      @click="handleDecideLeave(req.id, 'APPROVED')"
                    >
                      Approve
                    </button>
                    <button
                      :id="`btn-lv-reject-${req.id}`"
                      type="button"
                      class="btn btn-danger btn-sm"
                      @click="handleDecideLeave(req.id, 'REJECTED')"
                    >
                      Reject
                    </button>
                  </div>
                  <span v-else style="font-size: 0.75rem; color: var(--ink-muted)">Decided</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Public Holidays -->
      <div class="panel">
        <div class="panel-header">
          <h2 class="panel-title">Public Holidays ({{ holidays.length }})</h2>
        </div>
        <div class="panel-body">
          <form
            v-if="auth.canManageOrg"
            id="form-create-holiday"
            style="display: flex; flex-direction: column; gap: 0.75rem; margin-bottom: 1.2rem"
            @submit.prevent="handleCreateHoliday"
          >
            <div class="form-grid">
              <div class="field">
                <label for="hol-name">Holiday Name</label>
                <input id="hol-name" v-model="holidayForm.name" class="input" required placeholder="Independence Day" />
              </div>
              <div class="field">
                <label for="hol-date">Date</label>
                <input id="hol-date" v-model="holidayForm.holiday_date" type="date" class="input" required />
              </div>
              <div class="field">
                <label for="hol-branch">Scope</label>
                <select id="hol-branch" v-model="holidayForm.branch_id" class="select">
                  <option value="">All Branches (National)</option>
                  <option v-for="b in branches" :key="b.id" :value="b.id">{{ b.name }}</option>
                </select>
              </div>
              <div class="field">
                <label for="hol-mult">Worked OT Rate (%)</label>
                <input id="hol-mult" v-model.number="holidayForm.overtime_multiplier_x100" type="number" min="100" step="50" class="input mono" />
              </div>
            </div>
            <button id="btn-submit-holiday" type="submit" class="btn btn-secondary">+ Add Public Holiday</button>
          </form>

          <ul style="list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 0.45rem">
            <li
              v-for="h in holidays"
              :key="h.id"
              style="
                padding: 0.6rem 0.8rem;
                background: var(--bg-subtle);
                border-radius: 6px;
                display: flex;
                justify-content: space-between;
                align-items: center;
                font-size: 0.82rem;
              "
            >
              <div>
                <strong>{{ h.name }}</strong>
                <span style="color: var(--ink-secondary); margin-left: 0.4rem">
                  ({{ h.branch_id ? branchMap.get(h.branch_id)?.name : 'All Branches' }})
                </span>
              </div>
              <div class="mono">
                {{ h.holiday_date }} &middot; {{ (h.overtime_multiplier_x100 / 100).toFixed(1) }}x OT
              </div>
            </li>
          </ul>
        </div>
      </div>
    </div>

    <!-- Submit Leave Modal -->
    <div v-if="showLeaveModal" class="modal-backdrop" role="dialog" aria-modal="true">
      <div class="modal-card">
        <div class="panel-header">
          <h2 class="panel-title">Submit Employee Leave Request</h2>
          <button id="btn-close-leave-modal" type="button" class="btn btn-secondary btn-sm" @click="showLeaveModal = false">
            Close
          </button>
        </div>
        <form id="form-submit-leave" class="panel-body" @submit.prevent="handleSubmitLeave">
          <div class="form-grid">
            <div class="field">
              <label for="lv-emp">Employee</label>
              <select id="lv-emp" v-model="leaveForm.employee_id" class="select" required>
                <option v-for="e in employees" :key="e.id" :value="e.id">{{ e.full_name }}</option>
              </select>
            </div>
            <div class="field">
              <label for="lv-type">Leave Category</label>
              <select id="lv-type" v-model="leaveForm.leave_type_id" class="select" required>
                <option v-for="t in leaveTypes" :key="t.id" :value="t.id">
                  {{ t.name }} ({{ t.is_paid ? 'Paid' : 'Unpaid' }})
                </option>
              </select>
            </div>
            <div class="field">
              <label for="lv-start">Start Date</label>
              <input id="lv-start" v-model="leaveForm.start_date" type="date" class="input" required />
            </div>
            <div class="field">
              <label for="lv-end">End Date</label>
              <input id="lv-end" v-model="leaveForm.end_date" type="date" class="input" :disabled="leaveForm.is_half_day" required />
            </div>
            <div class="field" style="grid-column: 1 / -1">
              <label style="display: flex; align-items: center; gap: 0.5rem; cursor: pointer">
                <input id="lv-halfday" v-model="leaveForm.is_half_day" type="checkbox" />
                <span>Half-Day Leave (Single Date)</span>
              </label>
            </div>
            <div class="field" style="grid-column: 1 / -1">
              <label for="lv-reason">Reason / Medical Note Reference</label>
              <input id="lv-reason" v-model="leaveForm.reason" class="input" placeholder="Annual family vacation" />
            </div>
          </div>
          <div class="toolbar" style="justify-content: flex-end; margin-top: 1.25rem">
            <button id="btn-submit-leave" type="submit" class="btn btn-primary" :disabled="employees.length === 0">
              Submit Request
            </button>
          </div>
        </form>
      </div>
    </div>
  </section>
</template>
