<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { api } from '@/api/client';
import type { Branch, Department, MusterRollReport, PayrollSummaryRow } from '@/types/models';

const now = new Date();
const activeTab = ref<'payroll' | 'muster'>('payroll');
const selectedBranchId = ref('');
const selectedDeptId = ref('');

const dateFrom = ref(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-01`);
const dateTo = ref(now.toISOString().slice(0, 10));
const musterYear = ref(now.getFullYear());
const musterMonth = ref(now.getMonth() + 1);

const branches = ref<Branch[]>([]);
const departments = ref<Department[]>([]);
const payrollRows = ref<PayrollSummaryRow[]>([]);
const musterReport = ref<MusterRollReport | null>(null);

const loading = ref(false);
const errorMsg = ref('');

const filteredDepartments = computed(() =>
  selectedBranchId.value
    ? departments.value.filter((d) => d.branch_id === selectedBranchId.value)
    : departments.value,
);

const musterDayNumbers = computed(() =>
  musterReport.value ? Array.from({ length: musterReport.value.days_in_month }, (_, i) => i + 1) : [],
);

function musterCellStyle(code: string): string {
  if (code === 'P' || code === 'HW' || code === 'WW') return 'color: var(--status-present-ink); font-weight: 700;';
  if (code === 'L' || code === 'HD') return 'color: var(--status-late-ink); font-weight: 700;';
  if (code === 'A' || code === 'MO' || code === 'UL') return 'color: var(--status-danger-ink); font-weight: 700;';
  if (code === 'LV' || code === 'H') return 'color: var(--status-leave-ink); font-weight: 600;';
  return 'color: var(--ink-muted);';
}

async function loadReports(): Promise<void> {
  loading.value = true;
  errorMsg.value = '';
  try {
    const [bList, dList, pRows, mData] = await Promise.all([
      api.listBranches(),
      api.listDepartments(),
      api.getPayrollSummary({
        date_from: dateFrom.value,
        date_to: dateTo.value,
        branch_id: selectedBranchId.value || undefined,
        department_id: selectedDeptId.value || undefined,
      }),
      api.getMusterRoll({
        year: musterYear.value,
        month: musterMonth.value,
        branch_id: selectedBranchId.value || undefined,
        department_id: selectedDeptId.value || undefined,
      }),
    ]);
    branches.value = bList;
    departments.value = dList;
    payrollRows.value = pRows;
    musterReport.value = mData;
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to load reports';
  } finally {
    loading.value = false;
  }
}

async function exportPayroll(fmt: 'csv' | 'xlsx' | 'pdf'): Promise<void> {
  errorMsg.value = '';
  try {
    await api.downloadReportFile(
      'payroll-summary',
      {
        date_from: dateFrom.value,
        date_to: dateTo.value,
        branch_id: selectedBranchId.value || undefined,
        department_id: selectedDeptId.value || undefined,
        format: fmt,
      },
      `payroll_summary_${dateFrom.value}_to_${dateTo.value}.${fmt}`,
    );
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Payroll export failed';
  }
}

async function exportMuster(fmt: 'csv' | 'xlsx' | 'pdf'): Promise<void> {
  errorMsg.value = '';
  try {
    await api.downloadReportFile(
      'muster-roll',
      {
        year: musterYear.value,
        month: musterMonth.value,
        branch_id: selectedBranchId.value || undefined,
        department_id: selectedDeptId.value || undefined,
        format: fmt,
      },
      `muster_roll_${musterYear.value}_${String(musterMonth.value).padStart(2, '0')}.${fmt}`,
    );
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Muster roll export failed';
  }
}

async function exportDailyRegister(fmt: 'csv' | 'xlsx' | 'pdf'): Promise<void> {
  errorMsg.value = '';
  try {
    await api.downloadReportFile(
      'daily-register',
      {
        date_from: dateFrom.value,
        date_to: dateTo.value,
        branch_id: selectedBranchId.value || undefined,
        department_id: selectedDeptId.value || undefined,
        format: fmt,
      },
      `daily_register_${dateFrom.value}_to_${dateTo.value}.${fmt}`,
    );
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Daily register export failed';
  }
}

onMounted(loadReports);
</script>

<template>
  <section aria-labelledby="reports-heading">
    <div class="page-header">
      <div>
        <h1 id="reports-heading">Payroll Summaries, Monthly Muster Roll &amp; Exports</h1>
        <p class="page-description">
          Generate offline Excel (.xlsx), CSV, and signed PDF payroll attendance packs directly from the LAN server.
        </p>
      </div>

      <div class="toolbar">
        <button id="btn-export-daily-xlsx" type="button" class="btn btn-secondary btn-sm" @click="exportDailyRegister('xlsx')">
          Daily Register (.xlsx)
        </button>
        <button id="btn-refresh-reports" type="button" class="btn btn-primary btn-sm" :disabled="loading" @click="loadReports">
          {{ loading ? 'Generating…' : 'Refresh Data' }}
        </button>
      </div>
    </div>

    <div v-if="errorMsg" class="alert alert-error" role="alert">{{ errorMsg }}</div>

    <!-- Filters -->
    <div class="panel">
      <div class="panel-body toolbar">
        <div class="field" style="width: 170px">
          <label for="rep-branch">Branch</label>
          <select id="rep-branch" v-model="selectedBranchId" class="select" @change="selectedDeptId = ''; loadReports()">
            <option value="">All Branches</option>
            <option v-for="b in branches" :key="b.id" :value="b.id">{{ b.name }}</option>
          </select>
        </div>
        <div class="field" style="width: 170px">
          <label for="rep-dept">Department</label>
          <select id="rep-dept" v-model="selectedDeptId" class="select" @change="loadReports">
            <option value="">All Departments</option>
            <option v-for="d in filteredDepartments" :key="d.id" :value="d.id">{{ d.name }}</option>
          </select>
        </div>
        <template v-if="activeTab === 'payroll'">
          <div class="field" style="width: 150px">
            <label for="rep-date-from">Pay Period From</label>
            <input id="rep-date-from" v-model="dateFrom" type="date" class="input" @change="loadReports" />
          </div>
          <div class="field" style="width: 150px">
            <label for="rep-date-to">Pay Period To</label>
            <input id="rep-date-to" v-model="dateTo" type="date" class="input" @change="loadReports" />
          </div>
        </template>
        <template v-else>
          <div class="field" style="width: 110px">
            <label for="rep-year">Year</label>
            <input id="rep-year" v-model.number="musterYear" type="number" min="2020" max="2100" class="input mono" @change="loadReports" />
          </div>
          <div class="field" style="width: 110px">
            <label for="rep-month">Month</label>
            <input id="rep-month" v-model.number="musterMonth" type="number" min="1" max="12" class="input mono" @change="loadReports" />
          </div>
        </template>
      </div>
    </div>

    <div class="tab-bar" role="tablist">
      <button id="tab-payroll-summary" type="button" class="tab-btn" :class="{ active: activeTab === 'payroll' }" @click="activeTab = 'payroll'">
        Payroll Summary ({{ payrollRows.length }})
      </button>
      <button id="tab-muster-roll" type="button" class="tab-btn" :class="{ active: activeTab === 'muster' }" @click="activeTab = 'muster'">
        Monthly Muster Roll (1&ndash;31 Matrix)
      </button>
    </div>

    <!-- Tab 1: Payroll Summary -->
    <div v-if="activeTab === 'payroll'" class="panel">
      <div class="panel-header">
        <h2 class="panel-title">Payroll Attendance Summary ({{ dateFrom }} to {{ dateTo }})</h2>
        <div class="toolbar">
          <button id="btn-payroll-csv" type="button" class="btn btn-secondary btn-sm" @click="exportPayroll('csv')">Export CSV</button>
          <button id="btn-payroll-xlsx" type="button" class="btn btn-primary btn-sm" @click="exportPayroll('xlsx')">Export Excel (.xlsx)</button>
          <button id="btn-payroll-pdf" type="button" class="btn btn-secondary btn-sm" @click="exportPayroll('pdf')">Export PDF</button>
        </div>
      </div>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Employee</th>
              <th>Dept</th>
              <th>Scheduled</th>
              <th>Worked</th>
              <th>Paid Leave</th>
              <th>Absent</th>
              <th>Late (m)</th>
              <th>OT 1.5x (h)</th>
              <th>OT 2.0x (h)</th>
              <th>Payable Days</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="payrollRows.length === 0">
              <td colspan="10" style="text-align: center; padding: 2rem; color: var(--ink-muted)">
                No payroll attendance records found for this date range.
              </td>
            </tr>
            <tr v-for="r in payrollRows" :key="r.employee_id">
              <td>
                <div style="font-weight: 600">{{ r.full_name }}</div>
                <div class="mono" style="font-size: 0.74rem; color: var(--ink-muted)">{{ r.employee_code }} &middot; PIN {{ r.biometric_pin }}</div>
              </td>
              <td>{{ r.department_name }}</td>
              <td class="mono">{{ r.scheduled_days }}</td>
              <td class="mono">{{ r.days_worked }}</td>
              <td class="mono">{{ r.paid_leave_days }}</td>
              <td class="mono">{{ r.unpaid_or_absent_days }}</td>
              <td class="mono">{{ r.total_late_mins }}</td>
              <td class="mono">{{ r.approved_regular_ot_hours }}</td>
              <td class="mono">{{ r.approved_holiday_ot_hours }}</td>
              <td class="mono" style="font-weight: 700; color: var(--brand-ink)">{{ r.payable_days }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Tab 2: Monthly Muster Roll Matrix -->
    <div v-if="activeTab === 'muster' && musterReport" class="panel">
      <div class="panel-header">
        <h2 class="panel-title">Monthly Attendance Matrix ({{ musterReport.year }}-{{ String(musterReport.month).padStart(2, '0') }})</h2>
        <div class="toolbar">
          <button id="btn-muster-csv" type="button" class="btn btn-secondary btn-sm" @click="exportMuster('csv')">Export CSV</button>
          <button id="btn-muster-xlsx" type="button" class="btn btn-primary btn-sm" @click="exportMuster('xlsx')">Export Excel (.xlsx)</button>
          <button id="btn-muster-pdf" type="button" class="btn btn-secondary btn-sm" @click="exportMuster('pdf')">Export PDF</button>
        </div>
      </div>
      <div class="table-wrap">
        <table class="data-table" style="font-size: 0.76rem">
          <thead>
            <tr>
              <th>Employee</th>
              <th v-for="d in musterDayNumbers" :key="d" style="padding: 0.45rem 0.35rem; text-align: center">{{ d }}</th>
              <th>P</th>
              <th>L</th>
              <th>A</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="musterReport.rows.length === 0">
              <td :colspan="musterDayNumbers.length + 4" style="text-align: center; padding: 2rem; color: var(--ink-muted)">
                No staff records for this month.
              </td>
            </tr>
            <tr v-for="row in musterReport.rows" :key="row.employee_id">
              <td style="white-space: nowrap">
                <strong>{{ row.full_name }}</strong>
                <div class="mono" style="font-size: 0.7rem; color: var(--ink-muted)">{{ row.employee_code }}</div>
              </td>
              <td
                v-for="d in musterDayNumbers"
                :key="d"
                class="mono"
                style="padding: 0.45rem 0.3rem; text-align: center"
                :style="musterCellStyle(row.days[String(d)])"
              >
                {{ row.days[String(d)] }}
              </td>
              <td class="mono" style="font-weight: 700">{{ row.present_count }}</td>
              <td class="mono">{{ row.late_count }}</td>
              <td class="mono">{{ row.absent_count }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>
