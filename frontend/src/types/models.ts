export type UserRole =
  | 'SUPER_ADMIN'
  | 'HR_ADMIN'
  | 'BRANCH_MANAGER'
  | 'DEPT_SUPERVISOR'
  | 'PAYROLL_OFFICER';

export interface TokenResponse {
  access_token: string;
  token_type: string;
  role: UserRole;
  full_name: string;
  user_id: string;
}

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  branch_id: string | null;
  department_id: string | null;
  is_active: boolean;
  created_at: string;
}

export interface Branch {
  id: string;
  code: string;
  name: string;
  location: string | null;
  timezone: string;
  is_active: boolean;
}

export interface Department {
  id: string;
  branch_id: string;
  code: string;
  name: string;
  default_shift_id: string | null;
  is_active: boolean;
}

export type DeviceSyncMode = 'TCP_POLL_LIVE' | 'ADMS_PUSH' | 'USB_ONLY';

export interface Device {
  id: string;
  branch_id: string;
  name: string;
  serial_number: string;
  model_name: string | null;
  ip_address: string | null;
  port: number;
  sync_mode: DeviceSyncMode;
  status: string;
  last_seen_at: string | null;
  last_sync_at: string | null;
  is_active: boolean;
}

export interface Employee {
  id: string;
  branch_id: string;
  department_id: string;
  employee_code: string;
  biometric_pin: number;
  full_name: string;
  designation: string | null;
  phone: string | null;
  email: string | null;
  device_privilege: number;
  employment_status: string;
  joined_on: string | null;
}

export interface BiometricTemplateMeta {
  id: string;
  employee_id: string;
  finger_index: number;
  template_hash: string;
  template_version: string;
  source_device_id: string | null;
  updated_at: string;
}

export interface Shift {
  id: string;
  code: string;
  name: string;
  start_time: string;
  end_time: string;
  crosses_midnight: boolean;
  work_days_mask: string;
  capture_lookback_mins: number;
  capture_lookahead_mins: number;
  min_punch_gap_mins: number;
  grace_in_mins: number;
  late_deduction_mode: 'FROM_SHIFT_START' | 'AFTER_GRACE';
  early_out_grace_mins: number;
  break_duration_mins: number;
  min_overtime_mins: number;
  overtime_approval_mode: 'AUTO_APPROVE' | 'REQUIRES_APPROVAL';
  weekend_ot_multiplier_x100: number;
  holiday_ot_multiplier_x100: number;
  half_day_min_work_mins: number;
  full_day_min_work_mins: number;
  is_default: boolean;
  is_active: boolean;
}

export interface EmployeeShiftAssignment {
  id: string;
  employee_id: string;
  shift_id: string;
  effective_from: string;
  effective_to: string | null;
}

export interface Holiday {
  id: string;
  name: string;
  holiday_date: string;
  branch_id: string | null;
  is_recurring_annual: boolean;
  overtime_multiplier_x100: number;
}

export interface LeaveType {
  id: string;
  code: string;
  name: string;
  annual_quota_days: number;
  is_paid: boolean;
  requires_approval: boolean;
  is_active: boolean;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  leave_type_id: string;
  start_date: string;
  end_date: string;
  is_half_day: boolean;
  reason: string | null;
  status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'CANCELLED';
  reviewed_by_user_id: string | null;
  reviewed_at: string | null;
  review_comment: string | null;
  created_at: string;
}

export type RegularizationType = 'MISSED_PUNCH' | 'SHORT_PERMISSION' | 'OFFICIAL_DUTY';

export interface RegularizationRecord {
  id: string;
  employee_id: string;
  attendance_date: string;
  regularization_type: RegularizationType;
  override_in_at: string | null;
  override_out_at: string | null;
  excuse_mins: number;
  reason: string;
  status: 'PENDING' | 'APPROVED' | 'REJECTED';
  reviewed_by_user_id: string | null;
  reviewed_at: string | null;
  review_comment: string | null;
  created_at: string;
}

export interface DailyAttendanceRecord {
  id: string;
  employee_id: string;
  attendance_date: string;
  shift_id: string | null;
  first_in_at: string | null;
  last_out_at: string | null;
  punch_count: number;
  status: string;
  worked_mins: number;
  late_mins: number;
  early_out_mins: number;
  excused_mins: number;
  overtime_raw_mins: number;
  overtime_approved_mins: number;
  overtime_multiplier_x100: number;
  leave_request_id: string | null;
  regularization_id: string | null;
  is_regularized: boolean;
  remarks: string | null;
  updated_at: string;
}

export interface RawAttendanceLog {
  id: number;
  device_id: string | null;
  device_serial: string;
  biometric_pin: number;
  employee_id: string | null;
  punched_at: string;
  verify_mode: number;
  punch_state: number;
  ingestion_source: string;
  is_ignored_duplicate: boolean;
  ingested_at: string;
}

export interface TodayBoardSummary {
  target_date: string;
  total_active_employees: number;
  present_on_time: number;
  late: number;
  half_day: number;
  missed_out: number;
  on_leave: number;
  absent_or_not_yet_in: number;
  holiday_or_weekend: number;
}

export interface IngestionSummary {
  source: string;
  total_received: number;
  inserted: number;
  duplicates_skipped: number;
  debounced_flagged: number;
}

export interface LivePunchEvent {
  event: 'attendance_punch';
  log_id: number;
  biometric_pin: number;
  employee_id: string | null;
  employee_code: string | null;
  employee_name: string;
  punched_at: string;
  verify_mode: number;
  punch_state: number;
  device_serial: string;
  source: string;
  is_ignored_duplicate: boolean;
}

export interface PayrollSummaryRow {
  employee_id: string;
  employee_code: string;
  biometric_pin: number;
  full_name: string;
  branch_name: string;
  department_name: string;
  scheduled_days: number;
  days_worked: number;
  paid_leave_days: number;
  unpaid_or_absent_days: number;
  holiday_days: number;
  weekend_days: number;
  missed_out_days: number;
  total_worked_hours: number;
  total_late_mins: number;
  approved_regular_ot_hours: number;
  approved_holiday_ot_hours: number;
  payable_days: number;
}

export interface MusterRollRow {
  employee_id: string;
  employee_code: string;
  full_name: string;
  department_name: string;
  days: Record<string, string>;
  present_count: number;
  late_count: number;
  half_day_count: number;
  absent_count: number;
  leave_count: number;
}

export interface MusterRollReport {
  year: number;
  month: number;
  days_in_month: number;
  legend: Record<string, string>;
  rows: MusterRollRow[];
}

export interface NotificationOutboxItem {
  id: string;
  channel: 'EMAIL' | 'SMS' | 'WHATSAPP';
  recipient: string;
  subject: string | null;
  body: string;
  event_type: string;
  status: 'QUEUED' | 'SENT' | 'FAILED' | 'EXPIRED';
  attempts: number;
  max_attempts: number;
  next_attempt_at: string;
  expires_at: string | null;
  last_error: string | null;
  sent_at: string | null;
  created_at: string;
}

export interface NotificationDispatchSummary {
  checked: number;
  sent: number;
  requeued: number;
  failed: number;
  expired: number;
}

export interface AuditLogItem {
  id: number;
  actor_user_id: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  ip_address: string | null;
  details_json: string | null;
  created_at: string;
}

