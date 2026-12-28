import type {
  AuditLogItem,
  BiometricTemplateMeta,
  Branch,
  DailyAttendanceRecord,
  Department,
  Device,
  Employee,
  EmployeeShiftAssignment,
  Holiday,
  IngestionSummary,
  LeaveRequest,
  LeaveType,
  MusterRollReport,
  NotificationDispatchSummary,
  NotificationOutboxItem,
  PayrollSummaryRow,
  RawAttendanceLog,
  RegularizationRecord,
  Shift,
  TodayBoardSummary,
  TokenResponse,
  UserProfile,
  UserRole,
} from '@/types/models';

const TOKEN_KEY = 'bio_attendance_jwt';

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers ?? {});
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (!(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const response = await fetch(path, { ...init, headers });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const errBody = await response.json();
      if (errBody?.detail) {
        detail = typeof errBody.detail === 'string' ? errBody.detail : JSON.stringify(errBody.detail);
      }
    } catch {
      // Fallback to status text
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

function buildQuery(params: Record<string, string | number | undefined | null>): string {
  const usp = new URLSearchParams();
  for (const [key, val] of Object.entries(params)) {
    if (val !== undefined && val !== null && val !== '') {
      usp.set(key, String(val));
    }
  }
  const qs = usp.toString();
  return qs ? `?${qs}` : '';
}

export const api = {
  // Auth
  login: (email: string, password: string) =>
    requestJson<TokenResponse>('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  me: () => requestJson<UserProfile>('/api/v1/auth/me'),

  // Organization
  listBranches: () => requestJson<Branch[]>('/api/v1/org/branches'),
  createBranch: (payload: { code: string; name: string; location?: string; timezone?: string }) =>
    requestJson<Branch>('/api/v1/org/branches', { method: 'POST', body: JSON.stringify(payload) }),
  listDepartments: (branchId?: string) =>
    requestJson<Department[]>(`/api/v1/org/departments${buildQuery({ branch_id: branchId })}`),
  createDepartment: (payload: { branch_id: string; code: string; name: string; default_shift_id?: string | null }) =>
    requestJson<Department>('/api/v1/org/departments', { method: 'POST', body: JSON.stringify(payload) }),

  // ZKTeco Devices
  listDevices: () => requestJson<Device[]>('/api/v1/devices'),
  registerDevice: (payload: {
    branch_id: string;
    name: string;
    serial_number: string;
    model_name?: string;
    ip_address?: string | null;
    port?: number;
    comm_key?: string;
    sync_mode: string;
  }) => requestJson<Device>('/api/v1/devices', { method: 'POST', body: JSON.stringify(payload) }),
  pingDevice: (deviceId: string) =>
    requestJson<{ status: string; device_info: Record<string, unknown> }>(`/api/v1/devices/${deviceId}/ping`, {
      method: 'POST',
    }),
  syncDeviceLogs: (deviceId: string) =>
    requestJson<IngestionSummary>(`/api/v1/devices/${deviceId}/sync`, { method: 'POST' }),
  syncDeviceClock: (deviceId: string) =>
    requestJson<{ status: string; synced_local_time: string }>(`/api/v1/devices/${deviceId}/sync-clock`, {
      method: 'POST',
    }),
  uploadUsbDat: (deviceId: string, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return requestJson<IngestionSummary>(`/api/v1/devices/${deviceId}/import-usb-dat`, {
      method: 'POST',
      body: form,
    });
  },

  // Employees & Encrypted Biometrics
  listEmployees: (branchId?: string, departmentId?: string) =>
    requestJson<Employee[]>(
      `/api/v1/employees${buildQuery({ branch_id: branchId, department_id: departmentId })}`,
    ),
  createEmployee: (payload: {
    branch_id: string;
    department_id: string;
    employee_code: string;
    biometric_pin: number;
    full_name: string;
    designation?: string;
    phone?: string;
    email?: string;
    device_privilege?: number;
    joined_on?: string | null;
  }) => requestJson<Employee>('/api/v1/employees', { method: 'POST', body: JSON.stringify(payload) }),
  listEmployeeTemplates: (employeeId: string) =>
    requestJson<BiometricTemplateMeta[]>(`/api/v1/employees/${employeeId}/templates`),
  pushEmployeeToDevice: (employeeId: string, deviceId: string) =>
    requestJson<{ status: string; biometric_pin: number; pushed_templates: number }>(
      `/api/v1/employees/${employeeId}/push-to-device/${deviceId}`,
      { method: 'POST' },
    ),
  pullTemplatesFromDevice: (employeeId: string, deviceId: string) =>
    requestJson<{ status: string; biometric_pin: number; pulled_templates: number }>(
      `/api/v1/employees/${employeeId}/pull-templates/${deviceId}`,
      { method: 'POST' },
    ),

  // Shifts & Rosters
  listShifts: () => requestJson<Shift[]>('/api/v1/shifts'),
  createShift: (payload: Record<string, unknown>) =>
    requestJson<Shift>('/api/v1/shifts', { method: 'POST', body: JSON.stringify(payload) }),
  setDepartmentDefaultShift: (departmentId: string, shiftId: string | null) =>
    requestJson<Department>(`/api/v1/shifts/departments/${departmentId}/default-shift`, {
      method: 'PATCH',
      body: JSON.stringify({ default_shift_id: shiftId }),
    }),
  listShiftAssignments: (employeeId?: string) =>
    requestJson<EmployeeShiftAssignment[]>(`/api/v1/shifts/assignments${buildQuery({ employee_id: employeeId })}`),
  assignEmployeeShift: (payload: {
    employee_id: string;
    shift_id: string;
    effective_from: string;
    effective_to?: string | null;
  }) =>
    requestJson<EmployeeShiftAssignment>('/api/v1/shifts/assignments', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Public Holidays & Leave Requests
  listHolidays: (year?: number, branchId?: string) =>
    requestJson<Holiday[]>(`/api/v1/leaves/holidays${buildQuery({ year, branch_id: branchId })}`),
  createHoliday: (payload: {
    name: string;
    holiday_date: string;
    branch_id?: string | null;
    is_recurring_annual?: boolean;
    overtime_multiplier_x100?: number;
  }) => requestJson<Holiday>('/api/v1/leaves/holidays', { method: 'POST', body: JSON.stringify(payload) }),
  listLeaveTypes: () => requestJson<LeaveType[]>('/api/v1/leaves/types'),
  listLeaveRequests: (statusFilter?: string, employeeId?: string) =>
    requestJson<LeaveRequest[]>(
      `/api/v1/leaves/requests${buildQuery({ status_filter: statusFilter, employee_id: employeeId })}`,
    ),
  submitLeaveRequest: (payload: {
    employee_id: string;
    leave_type_id: string;
    start_date: string;
    end_date: string;
    is_half_day?: boolean;
    reason?: string;
  }) => requestJson<LeaveRequest>('/api/v1/leaves/requests', { method: 'POST', body: JSON.stringify(payload) }),
  decideLeaveRequest: (requestId: string, decision: 'APPROVED' | 'REJECTED', comment?: string) =>
    requestJson<LeaveRequest>(`/api/v1/leaves/requests/${requestId}/decide`, {
      method: 'POST',
      body: JSON.stringify({ decision, comment }),
    }),

  // Daily Attendance, Live Today Board, Exceptions, OT & Regularizations
  getTodayBoard: (params: { target_date?: string; branch_id?: string; department_id?: string } = {}) =>
    requestJson<TodayBoardSummary>(`/api/v1/attendance/today-board${buildQuery(params)}`),
  recomputeRange: (payload: {
    date_from: string;
    date_to: string;
    branch_id?: string | null;
    department_id?: string | null;
    employee_id?: string | null;
  }) =>
    requestJson<{ employees_processed: number; days_evaluated: number; records_upserted: number }>(
      '/api/v1/attendance/recompute',
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  listDailyAttendance: (params: {
    date_from: string;
    date_to: string;
    branch_id?: string;
    department_id?: string;
    employee_id?: string;
    status_filter?: string;
  }) => requestJson<DailyAttendanceRecord[]>(`/api/v1/attendance/daily${buildQuery(params)}`),
  listExceptions: (params: {
    date_from: string;
    date_to: string;
    branch_id?: string;
    department_id?: string;
  }) => requestJson<DailyAttendanceRecord[]>(`/api/v1/attendance/exceptions${buildQuery(params)}`),
  listRawLogs: (params: { employee_id?: string; biometric_pin?: number; limit?: number } = {}) =>
    requestJson<RawAttendanceLog[]>(`/api/v1/attendance/raw-logs${buildQuery(params)}`),
  approveOvertime: (dailyId: string, approvedOvertimeMins: number, remarks?: string) =>
    requestJson<DailyAttendanceRecord>(`/api/v1/attendance/daily/${dailyId}/approve-overtime`, {
      method: 'POST',
      body: JSON.stringify({ approved_overtime_mins: approvedOvertimeMins, remarks }),
    }),
  listRegularizations: (statusFilter?: string, employeeId?: string) =>
    requestJson<RegularizationRecord[]>(
      `/api/v1/attendance/regularizations${buildQuery({ status_filter: statusFilter, employee_id: employeeId })}`,
    ),
  createRegularization: (payload: {
    employee_id: string;
    attendance_date: string;
    regularization_type: 'MISSED_PUNCH' | 'SHORT_PERMISSION' | 'OFFICIAL_DUTY';
    override_in_at?: string | null;
    override_out_at?: string | null;
    excuse_mins?: number;
    reason: string;
    auto_approve?: boolean;
  }) =>
    requestJson<RegularizationRecord>('/api/v1/attendance/regularizations', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  decideRegularization: (regId: string, decision: 'APPROVED' | 'REJECTED', comment?: string) =>
    requestJson<RegularizationRecord>(`/api/v1/attendance/regularizations/${regId}/decide`, {
      method: 'POST',
      body: JSON.stringify({ decision, comment }),
    }),

  // Phase 4: Reports & Payroll Exports (JSON + Authenticated Blob Download)
  getPayrollSummary: (params: {
    date_from: string;
    date_to: string;
    branch_id?: string;
    department_id?: string;
  }) =>
    requestJson<PayrollSummaryRow[]>(
      `/api/v1/reports/payroll-summary${buildQuery({ ...params, format: 'json' })}`,
    ),
  getMusterRoll: (params: {
    year: number;
    month: number;
    branch_id?: string;
    department_id?: string;
  }) =>
    requestJson<MusterRollReport>(
      `/api/v1/reports/muster-roll${buildQuery({ ...params, format: 'json' })}`,
    ),
  downloadReportFile: async (
    endpoint: 'payroll-summary' | 'muster-roll' | 'daily-register',
    params: Record<string, string | number | undefined | null>,
    fallbackFilename: string,
  ): Promise<void> => {
    const token = getStoredToken();
    const headers = new Headers();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const resp = await fetch(`/api/v1/reports/${endpoint}${buildQuery(params)}`, { headers });
    if (!resp.ok) throw new Error(`Export failed (HTTP ${resp.status})`);
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = fallbackFilename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  // Phase 4: RBAC Users, Notification Outbox & Audit Logs
  listUsers: () => requestJson<UserProfile[]>('/api/v1/auth/users'),
  createUser: (payload: {
    email: string;
    full_name: string;
    password: string;
    role: UserRole;
    branch_id?: string | null;
    department_id?: string | null;
  }) => requestJson<UserProfile>('/api/v1/auth/users', { method: 'POST', body: JSON.stringify(payload) }),
  listOutbox: (statusFilter?: string) =>
    requestJson<NotificationOutboxItem[]>(
      `/api/v1/notifications/outbox${buildQuery({ status_filter: statusFilter })}`,
    ),
  enqueueNotification: (payload: {
    channel: 'EMAIL' | 'SMS' | 'WHATSAPP';
    recipient: string;
    subject?: string;
    body: string;
    event_type?: string;
    ttl_minutes?: number;
  }) =>
    requestJson<NotificationOutboxItem>('/api/v1/notifications/enqueue', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  dispatchOutboxNow: () =>
    requestJson<NotificationDispatchSummary>('/api/v1/notifications/dispatch-now', { method: 'POST' }),
  listAuditLogs: (action?: string, limit = 100) =>
    requestJson<AuditLogItem[]>(`/api/v1/notifications/audit-logs${buildQuery({ action, limit })}`),
};
