<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { api } from '@/api/client';
import StatusBadge from '@/components/StatusBadge.vue';
import { useLiveFeedStore } from '@/stores/liveFeed';
import type {
  Branch,
  DailyAttendanceRecord,
  Department,
  Employee,
  RawAttendanceLog,
  TodayBoardSummary,
} from '@/types/models';
import {
  formatDateTimeShort,
  formatMinutesAsHours,
  formatTimeShort,
  punchStateLabel,
  todayIsoDate,
  verifyModeLabel,
} from '@/utils/formatters';

const liveFeed = useLiveFeedStore();

const targetDate = ref(todayIsoDate());
const selectedBranchId = ref('');
const selectedDeptId = ref('');
const loading = ref(false);
const errorMsg = ref('');

const branches = ref<Branch[]>([]);
const departments = ref<Department[]>([]);
const employees = ref<Employee[]>([]);
const board = ref<TodayBoardSummary | null>(null);
const dailyRows = ref<DailyAttendanceRecord[]>([]);
const initialRawLogs = ref<RawAttendanceLog[]>([]);

const employeeById = computed(() => {
  const map = new Map<string, Employee>();
  for (const emp of employees.value) {
    map.set(emp.id, emp);
  }
  return map;
});

const filteredDepartments = computed(() =>
  selectedBranchId.value
    ? departments.value.filter((d) => d.branch_id === selectedBranchId.value)
    : departments.value,
);

const combinedTicker = computed(() => {
  if (liveFeed.recentPunches.length > 0) {
    return liveFeed.recentPunches;
  }
  return initialRawLogs.value.slice(0, 20).map((r) => {
    const emp = r.employee_id ? employeeById.value.get(r.employee_id) : undefined;
    return {
      event: 'attendance_punch' as const,
      log_id: r.id,
      biometric_pin: r.biometric_pin,
      employee_id: r.employee_id,
      employee_code: emp?.employee_code ?? null,
      employee_name: emp?.full_name ?? `PIN #${r.biometric_pin}`,
      punched_at: r.punched_at,
      verify_mode: r.verify_mode,
      punch_state: r.punch_state,
      device_serial: r.device_serial,
      source: r.ingestion_source,
      is_ignored_duplicate: r.is_ignored_duplicate,
    };
  });
});

async function loadReferenceData(): Promise<void> {
  const [bList, dList, eList] = await Promise.all([
    api.listBranches(),
    api.listDepartments(),
    api.listEmployees(),
  ]);
  branches.value = bList;
  departments.value = dList;
  employees.value = eList;
}

async function refreshBoard(): Promise<void> {
  loading.value = true;
  errorMsg.value = '';
  try {
    const [summary, sheets, raw] = await Promise.all([
      api.getTodayBoard({
        target_date: targetDate.value,
        branch_id: selectedBranchId.value || undefined,
        department_id: selectedDeptId.value || undefined,
      }),
      api.listDailyAttendance({
        date_from: targetDate.value,
        date_to: targetDate.value,
        branch_id: selectedBranchId.value || undefined,
        department_id: selectedDeptId.value || undefined,
      }),
      api.listRawLogs({ limit: 25 }),
    ]);
    board.value = summary;
    dailyRows.value = sheets;
    initialRawLogs.value = raw;
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to load live board';
  } finally {
    loading.value = false;
  }
}

watch(
  () => liveFeed.lastPunchAt,
  (ts) => {
    if (ts) {
      refreshBoard();
    }
  },
);

onMounted(async () => {
  await loadReferenceData();
  await refreshBoard();
});
</script>

<template>
  <section aria-labelledby="live-board-heading">
    <div class="page-header">
      <div>
        <h1 id="live-board-heading">Live Reception &amp; Today Attendance Board</h1>
        <p class="page-description">
          Real-time biometric check-ins streamed from ZKTeco standalone terminals across the office LAN.
        </p>
      </div>

      <div class="toolbar">
        <input
          id="filter-board-date"
          v-model="targetDate"
          type="date"
          class="input"
          style="width: 155px"
          aria-label="Attendance Date"
          @change="refreshBoard"
        />
        <select
          id="filter-board-branch"
          v-model="selectedBranchId"
          class="select"
          style="width: 180px"
          aria-label="Filter Branch"
          @change="
            selectedDeptId = '';
            refreshBoard();
          "
        >
          <option value="">All Branches</option>
          <option v-for="b in branches" :key="b.id" :value="b.id">{{ b.name }}</option>
        </select>
        <select
          id="filter-board-dept"
          v-model="selectedDeptId"
          class="select"
          style="width: 180px"
          aria-label="Filter Department"
          @change="refreshBoard"
        >
          <option value="">All Departments</option>
          <option v-for="d in filteredDepartments" :key="d.id" :value="d.id">{{ d.name }}</option>
        </select>
        <button id="btn-board-refresh" type="button" class="btn btn-primary" :disabled="loading" @click="refreshBoard">
          {{ loading ? 'Refreshing…' : 'Refresh Board' }}
        </button>
      </div>
    </div>

    <div v-if="errorMsg" class="alert alert-error" role="alert">{{ errorMsg }}</div>

    <div v-if="board" class="kpi-grid">
      <article class="kpi-card">
        <div class="kpi-label">Active Workforce</div>
        <div class="kpi-value">{{ board.total_active_employees }}</div>
        <div class="kpi-meta">Scheduled for {{ board.target_date }}</div>
      </article>
      <article class="kpi-card">
        <div class="kpi-label">Present On-Time</div>
        <div class="kpi-value" style="color: var(--status-present-ink)">{{ board.present_on_time }}</div>
        <div class="kpi-meta">Within shift grace window</div>
      </article>
      <article class="kpi-card">
        <div class="kpi-label">Late Arrivals</div>
        <div class="kpi-value" style="color: var(--status-late-ink)">{{ board.late }}</div>
        <div class="kpi-meta">Arrived past grace cutoff</div>
      </article>
      <article class="kpi-card">
        <div class="kpi-label">Missed Out / Half-Day</div>
        <div class="kpi-value" style="color: var(--status-danger-ink)">
          {{ board.missed_out + board.half_day }}
        </div>
        <div class="kpi-meta">{{ board.missed_out }} single-punch &middot; {{ board.half_day }} half-day</div>
      </article>
      <article class="kpi-card">
        <div class="kpi-label">On Approved Leave</div>
        <div class="kpi-value" style="color: var(--status-leave-ink)">{{ board.on_leave }}</div>
        <div class="kpi-meta">{{ board.holiday_or_weekend }} holiday/rest day</div>
      </article>
      <article class="kpi-card">
        <div class="kpi-label">Absent / Not Yet In</div>
        <div class="kpi-value">{{ board.absent_or_not_yet_in }}</div>
        <div class="kpi-meta">No terminal scan recorded</div>
      </article>
    </div>

    <div class="split-grid">
      <!-- Left: Computed Daily Roster -->
      <section class="panel" aria-labelledby="today-sheet-title">
        <div class="panel-header">
          <h2 id="today-sheet-title" class="panel-title">Daily Attendance Status ({{ targetDate }})</h2>
          <span style="font-size: 0.78rem; color: var(--ink-muted)">{{ dailyRows.length }} staff records</span>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Employee</th>
                <th>First In</th>
                <th>Last Out</th>
                <th>Worked</th>
                <th>Late</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="dailyRows.length === 0">
                <td colspan="6" style="text-align: center; color: var(--ink-muted); padding: 1.75rem">
                  No active employee sheets found for this date/filter.
                </td>
              </tr>
              <tr v-for="row in dailyRows" :key="row.id">
                <td>
                  <div style="font-weight: 600">
                    {{ employeeById.get(row.employee_id)?.full_name ?? row.employee_id }}
                  </div>
                  <div class="mono" style="font-size: 0.74rem; color: var(--ink-muted)">
                    {{ employeeById.get(row.employee_id)?.employee_code ?? '' }} &middot; PIN
                    {{ employeeById.get(row.employee_id)?.biometric_pin ?? '—' }}
                  </div>
                </td>
                <td class="mono">{{ formatTimeShort(row.first_in_at) }}</td>
                <td class="mono">{{ formatTimeShort(row.last_out_at) }}</td>
                <td class="tabular">{{ formatMinutesAsHours(row.worked_mins) }}</td>
                <td class="tabular">
                  <span v-if="row.late_mins > 0" style="color: var(--status-late-ink); font-weight: 600">
                    {{ row.late_mins }}m
                  </span>
                  <span v-else style="color: var(--ink-muted)">0m</span>
                </td>
                <td>
                  <StatusBadge :status="row.status" />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- Right: Live ZKTeco Fingerprint Ticker -->
      <section class="panel" aria-labelledby="live-ticker-title">
        <div class="panel-header">
          <h2 id="live-ticker-title" class="panel-title">Live ZKTeco Fingerprint Stream</h2>
          <span class="mono" style="font-size: 0.75rem; color: var(--ink-muted)">Port 4370 &amp; /iclock</span>
        </div>
        <div style="max-height: 520px; overflow-y: auto">
          <div
            v-if="combinedTicker.length === 0"
            style="padding: 2rem 1.25rem; text-align: center; color: var(--ink-muted)"
          >
            Waiting for ZKTeco fingerprint punches…
          </div>
          <div
            v-for="evt in combinedTicker"
            :key="evt.log_id"
            style="
              padding: 0.75rem 1.1rem;
              border-bottom: 1px solid var(--border-subtle);
              display: flex;
              align-items: center;
              justify-content: space-between;
              gap: 0.75rem;
            "
          >
            <div>
              <div style="font-weight: 600">{{ evt.employee_name }}</div>
              <div style="font-size: 0.75rem; color: var(--ink-secondary)">
                PIN <span class="mono">{{ evt.biometric_pin }}</span> &middot; {{ verifyModeLabel(evt.verify_mode) }}
                &middot; {{ evt.device_serial }} ({{ evt.source }})
              </div>
            </div>
            <div style="text-align: right">
              <div class="mono" style="font-weight: 600; font-size: 0.82rem">
                {{ formatDateTimeShort(evt.punched_at) }}
              </div>
              <StatusBadge
                :status="evt.is_ignored_duplicate ? 'PENDING' : 'PRESENT'"
                :label="evt.is_ignored_duplicate ? 'Debounced Tap' : punchStateLabel(evt.punch_state)"
              />
            </div>
          </div>
        </div>
      </section>
    </div>
  </section>
</template>
