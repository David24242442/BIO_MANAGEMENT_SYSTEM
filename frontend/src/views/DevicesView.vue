<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue';
import { api } from '@/api/client';
import StatusBadge from '@/components/StatusBadge.vue';
import { useAuthStore } from '@/stores/auth';
import type { Branch, Device, IngestionSummary } from '@/types/models';
import { formatDateTimeShort } from '@/utils/formatters';

const auth = useAuthStore();

const branches = ref<Branch[]>([]);
const devices = ref<Device[]>([]);
const busyDeviceId = ref<string | null>(null);
const feedbackMsg = ref('');
const errorMsg = ref('');

const showRegisterModal = ref(false);
const usbTargetDevice = ref<Device | null>(null);
const usbFile = ref<File | null>(null);
const lastIngestion = ref<IngestionSummary | null>(null);
const diagnosticReport = ref<{ deviceName: string; info: Record<string, unknown> } | null>(null);

const newDevice = reactive({
  branch_id: '',
  name: '',
  serial_number: '',
  model_name: 'ZKTeco K40 Pro',
  ip_address: '192.168.1.201',
  port: 4370,
  comm_key: '0',
  sync_mode: 'TCP_POLL_LIVE',
});

async function loadAll(): Promise<void> {
  const [bList, dList] = await Promise.all([api.listBranches(), api.listDevices()]);
  branches.value = bList;
  devices.value = dList;
  if (!newDevice.branch_id && bList.length > 0) {
    newDevice.branch_id = bList[0].id;
  }
}

async function handleRegisterDevice(): Promise<void> {
  errorMsg.value = '';
  feedbackMsg.value = '';
  try {
    await api.registerDevice({
      branch_id: newDevice.branch_id,
      name: newDevice.name,
      serial_number: newDevice.serial_number,
      model_name: newDevice.model_name,
      ip_address: newDevice.sync_mode === 'TCP_POLL_LIVE' ? newDevice.ip_address : newDevice.ip_address || null,
      port: newDevice.port,
      comm_key: newDevice.comm_key,
      sync_mode: newDevice.sync_mode,
    });
    showRegisterModal.value = false;
    newDevice.name = '';
    newDevice.serial_number = '';
    feedbackMsg.value = 'ZKTeco terminal registered with AES-256 encrypted CommKey.';
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Failed to register device';
  }
}

async function handlePing(dev: Device): Promise<void> {
  busyDeviceId.value = dev.id;
  errorMsg.value = '';
  feedbackMsg.value = '';
  try {
    const res = await api.pingDevice(dev.id);
    diagnosticReport.value = { deviceName: dev.name, info: res.device_info };
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'TCP 4370 ping failed';
  } finally {
    busyDeviceId.value = null;
  }
}

async function handlePullLogs(dev: Device): Promise<void> {
  busyDeviceId.value = dev.id;
  errorMsg.value = '';
  feedbackMsg.value = '';
  try {
    const summary = await api.syncDeviceLogs(dev.id);
    lastIngestion.value = summary;
    feedbackMsg.value = `Pulled ${summary.total_received} buffered punches from ${dev.name} (${summary.inserted} new, ${summary.duplicates_skipped} duplicates skipped).`;
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Device log sync failed';
  } finally {
    busyDeviceId.value = null;
  }
}

async function handleSyncClock(dev: Device): Promise<void> {
  busyDeviceId.value = dev.id;
  errorMsg.value = '';
  try {
    const res = await api.syncDeviceClock(dev.id);
    feedbackMsg.value = `Synchronized ${dev.name} RTC clock to ${res.synced_local_time}.`;
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'Clock sync failed';
  } finally {
    busyDeviceId.value = null;
  }
}

function onUsbFileChange(ev: Event): void {
  const input = ev.target as HTMLInputElement;
  usbFile.value = input.files?.[0] ?? null;
}

async function submitUsbImport(): Promise<void> {
  if (!usbTargetDevice.value || !usbFile.value) return;
  busyDeviceId.value = usbTargetDevice.value.id;
  errorMsg.value = '';
  try {
    const summary = await api.uploadUsbDat(usbTargetDevice.value.id, usbFile.value);
    lastIngestion.value = summary;
    feedbackMsg.value = `USB file imported for ${usbTargetDevice.value.name}: ${summary.inserted} new punches (${summary.duplicates_skipped} duplicates ignored, ${summary.debounced_flagged} rapid double-taps debounced).`;
    usbTargetDevice.value = null;
    usbFile.value = null;
    await loadAll();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : 'USB attlog.dat import failed';
  } finally {
    busyDeviceId.value = null;
  }
}

onMounted(loadAll);
</script>

<template>
  <section aria-labelledby="devices-heading">
    <div class="page-header">
      <div>
        <h1 id="devices-heading">ZKTeco Biometric Terminals &amp; Offline USB Sync</h1>
        <p class="page-description">
          Manage LAN TCP/IP Port 4370 terminals, `/iclock` ADMS push units, RTC clock sync, and USB `SSR_AttLog.dat` uploads.
        </p>
      </div>

      <button
        v-if="auth.canManageOrg"
        id="btn-open-register-device"
        type="button"
        class="btn btn-primary"
        @click="showRegisterModal = true"
      >
        + Register ZKTeco Terminal
      </button>
    </div>

    <div v-if="errorMsg" class="alert alert-error" role="alert">{{ errorMsg }}</div>
    <div v-if="feedbackMsg" class="alert alert-success" role="status">{{ feedbackMsg }}</div>

    <div class="panel">
      <div class="panel-header">
        <h2 class="panel-title">Registered Standalone Terminals ({{ devices.length }})</h2>
      </div>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Terminal Name &amp; Model</th>
              <th>Serial Number</th>
              <th>Network / Mode</th>
              <th>Status</th>
              <th>Last Seen / Synced</th>
              <th>Hardware Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="devices.length === 0">
              <td colspan="6" style="text-align: center; padding: 2rem; color: var(--ink-muted)">
                No ZKTeco terminals registered yet. Click "+ Register ZKTeco Terminal" to add a K40, K14, LX50, or F18 unit.
              </td>
            </tr>
            <tr v-for="dev in devices" :key="dev.id">
              <td>
                <div style="font-weight: 600">{{ dev.name }}</div>
                <div style="font-size: 0.76rem; color: var(--ink-muted)">{{ dev.model_name || 'ZKTeco Terminal' }}</div>
              </td>
              <td class="mono">{{ dev.serial_number }}</td>
              <td>
                <div class="mono">{{ dev.ip_address ? `${dev.ip_address}:${dev.port}` : 'HTTP Push / USB' }}</div>
                <div style="font-size: 0.74rem; color: var(--ink-secondary)">{{ dev.sync_mode }}</div>
              </td>
              <td><StatusBadge :status="dev.status" /></td>
              <td style="font-size: 0.78rem">
                <div>Seen: <span class="mono">{{ formatDateTimeShort(dev.last_seen_at) }}</span></div>
                <div style="color: var(--ink-muted)">
                  Sync: <span class="mono">{{ formatDateTimeShort(dev.last_sync_at) }}</span>
                </div>
              </td>
              <td>
                <div class="toolbar">
                  <button
                    :id="`btn-ping-${dev.serial_number}`"
                    type="button"
                    class="btn btn-secondary btn-sm"
                    :disabled="busyDeviceId === dev.id || !dev.ip_address"
                    @click="handlePing(dev)"
                  >
                    Ping 4370
                  </button>
                  <button
                    :id="`btn-sync-${dev.serial_number}`"
                    type="button"
                    class="btn btn-primary btn-sm"
                    :disabled="busyDeviceId === dev.id || !dev.ip_address"
                    @click="handlePullLogs(dev)"
                  >
                    Pull Logs
                  </button>
                  <button
                    :id="`btn-clock-${dev.serial_number}`"
                    type="button"
                    class="btn btn-secondary btn-sm"
                    :disabled="busyDeviceId === dev.id || !dev.ip_address"
                    @click="handleSyncClock(dev)"
                  >
                    Sync Clock
                  </button>
                  <button
                    :id="`btn-usb-${dev.serial_number}`"
                    type="button"
                    class="btn btn-secondary btn-sm"
                    @click="usbTargetDevice = dev"
                  >
                    USB .dat Import
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Register ZKTeco Terminal Modal -->
    <div v-if="showRegisterModal" class="modal-backdrop" role="dialog" aria-modal="true">
      <div class="modal-card">
        <div class="panel-header">
          <h2 class="panel-title">Register ZKTeco Fingerprint Terminal</h2>
          <button id="btn-close-register-device" type="button" class="btn btn-secondary btn-sm" @click="showRegisterModal = false">
            Close
          </button>
        </div>
        <form id="form-register-device" class="panel-body" @submit.prevent="handleRegisterDevice">
          <div class="form-grid">
            <div class="field">
              <label for="dev-branch">Branch</label>
              <select id="dev-branch" v-model="newDevice.branch_id" class="select" required>
                <option v-for="b in branches" :key="b.id" :value="b.id">{{ b.name }} ({{ b.code }})</option>
              </select>
            </div>
            <div class="field">
              <label for="dev-name">Location Label</label>
              <input id="dev-name" v-model="newDevice.name" class="input" required placeholder="Main Entrance Gate K40" />
            </div>
            <div class="field">
              <label for="dev-sn">Device Serial Number (SN)</label>
              <input id="dev-sn" v-model="newDevice.serial_number" class="input mono" required placeholder="ZKK40GH001" />
            </div>
            <div class="field">
              <label for="dev-model">ZKTeco Hardware Model</label>
              <input id="dev-model" v-model="newDevice.model_name" class="input" placeholder="ZKTeco K40 Pro" />
            </div>
            <div class="field">
              <label for="dev-mode">Ingestion Mode</label>
              <select id="dev-mode" v-model="newDevice.sync_mode" class="select">
                <option value="TCP_POLL_LIVE">LAN TCP/IP Port 4370 (pyzk)</option>
                <option value="ADMS_PUSH">ADMS / ICLOCK HTTP Push</option>
                <option value="USB_ONLY">Air-Gapped USB Flash (.dat)</option>
              </select>
            </div>
            <div class="field">
              <label for="dev-ip">Static LAN IP Address</label>
              <input id="dev-ip" v-model="newDevice.ip_address" class="input mono" placeholder="192.168.1.201" />
            </div>
            <div class="field">
              <label for="dev-port">TCP Port</label>
              <input id="dev-port" v-model.number="newDevice.port" type="number" class="input mono" required />
            </div>
            <div class="field">
              <label for="dev-commkey">ZKTeco CommKey Password</label>
              <input id="dev-commkey" v-model="newDevice.comm_key" type="password" class="input mono" placeholder="0" />
            </div>
          </div>
          <div class="toolbar" style="justify-content: flex-end; margin-top: 1.25rem">
            <button id="btn-submit-device" type="submit" class="btn btn-primary">Save Encrypted Terminal</button>
          </div>
        </form>
      </div>
    </div>

    <!-- USB attlog.dat Upload Modal -->
    <div v-if="usbTargetDevice" class="modal-backdrop" role="dialog" aria-modal="true">
      <div class="modal-card">
        <div class="panel-header">
          <h2 class="panel-title">Import USB Flash Export ({{ usbTargetDevice.name }})</h2>
          <button id="btn-close-usb-modal" type="button" class="btn btn-secondary btn-sm" @click="usbTargetDevice = null">
            Close
          </button>
        </div>
        <form id="form-usb-dat-upload" class="panel-body" @submit.prevent="submitUsbImport">
          <p style="margin-top: 0; font-size: 0.85rem; color: var(--ink-secondary)">
            Plug a FAT32 USB stick into the ZKTeco keypad (<em>Menu &rarr; USB Manager &rarr; Download &rarr; Attendance Data</em>)
            and select the exported <span class="mono">SSR_AttLog.dat</span> or <span class="mono">{{ usbTargetDevice.serial_number }}_attlog.dat</span> file.
          </p>
          <div class="field">
            <label for="input-usb-dat-file">ZKTeco Attendance Log File (.dat / .txt)</label>
            <input id="input-usb-dat-file" type="file" accept=".dat,.txt,.log" class="input" required @change="onUsbFileChange" />
          </div>
          <div class="toolbar" style="justify-content: flex-end; margin-top: 1.2rem">
            <button id="btn-submit-usb-dat" type="submit" class="btn btn-primary" :disabled="!usbFile">
              Deduplicate &amp; Import Punches
            </button>
          </div>
        </form>
      </div>
    </div>

    <!-- Hardware Diagnostics Modal -->
    <div v-if="diagnosticReport" class="modal-backdrop" role="dialog" aria-modal="true">
      <div class="modal-card">
        <div class="panel-header">
          <h2 class="panel-title">Hardware Diagnostics — {{ diagnosticReport.deviceName }}</h2>
          <button id="btn-close-diag" type="button" class="btn btn-secondary btn-sm" @click="diagnosticReport = null">
            Close
          </button>
        </div>
        <div class="panel-body">
          <pre class="mono" style="background: var(--bg-subtle); padding: 0.9rem; border-radius: 8px; overflow-x: auto; font-size: 0.8rem">{{ JSON.stringify(diagnosticReport.info, null, 2) }}</pre>
        </div>
      </div>
    </div>
  </section>
</template>
