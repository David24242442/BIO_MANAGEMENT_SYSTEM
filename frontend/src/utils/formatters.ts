/**
 * Pure formatting and ZKTeco mapping helpers used across the Vue 3 LAN views.
 */

export const ZK_FINGER_LABELS: Record<number, string> = {
  0: 'Left Pinky (0)',
  1: 'Left Ring (1)',
  2: 'Left Middle (2)',
  3: 'Left Index (3)',
  4: 'Left Thumb (4)',
  5: 'Right Thumb (5)',
  6: 'Right Index (6)',
  7: 'Right Middle (7)',
  8: 'Right Ring (8)',
  9: 'Right Pinky (9)',
};

export function fingerIndexLabel(index: number): string {
  return ZK_FINGER_LABELS[index] ?? `Finger #${index}`;
}

export function formatMinutesAsHours(mins: number): string {
  if (!mins || mins <= 0) return '0h 00m';
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return `${h}h ${String(m).padStart(2, '0')}m`;
}

export function formatTimeShort(isoOrTime: string | null | undefined): string {
  if (!isoOrTime) return '—';
  if (/^\d{2}:\d{2}(:\d{2})?$/.test(isoOrTime)) {
    return isoOrTime.slice(0, 5);
  }
  const d = new Date(isoOrTime);
  if (Number.isNaN(d.getTime())) return String(isoOrTime);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
}

export function formatDateTimeShort(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return `${d.toISOString().slice(0, 10)} ${d.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  })}`;
}

export function todayIsoDate(): string {
  return new Date().toISOString().slice(0, 10);
}

export type BadgeVariant = 'present' | 'late' | 'danger' | 'leave' | 'neutral';

export function statusBadgeVariant(status: string): BadgeVariant {
  switch (status.toUpperCase()) {
    case 'PRESENT':
    case 'ONLINE':
    case 'APPROVED':
    case 'HOLIDAY_WORKED':
    case 'WEEKEND_WORKED':
      return 'present';
    case 'LATE':
    case 'HALF_DAY':
    case 'PENDING':
      return 'late';
    case 'MISSED_OUT':
    case 'ABSENT':
    case 'OFFLINE':
    case 'REJECTED':
    case 'ERROR':
      return 'danger';
    case 'ON_LEAVE':
    case 'UNPAID_LEAVE':
    case 'HOLIDAY':
      return 'leave';
    default:
      return 'neutral';
  }
}

export function verifyModeLabel(mode: number): string {
  switch (mode) {
    case 1:
      return 'Fingerprint';
    case 0:
      return 'PIN / Password';
    case 2:
      return 'RFID Card';
    case 15:
      return 'Face';
    default:
      return `Mode ${mode}`;
  }
}

export function punchStateLabel(state: number): string {
  switch (state) {
    case 0:
      return 'Check-In';
    case 1:
      return 'Check-Out';
    case 2:
      return 'Break-Out';
    case 3:
      return 'Break-In';
    case 4:
      return 'OT-In';
    case 5:
      return 'OT-Out';
    default:
      return 'Auto';
  }
}
