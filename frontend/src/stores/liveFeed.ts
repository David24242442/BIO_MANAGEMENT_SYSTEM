import { ref } from 'vue';
import { defineStore } from 'pinia';
import type { LivePunchEvent } from '@/types/models';

const MAX_RECENT_EVENTS = 40;

export const useLiveFeedStore = defineStore('liveFeed', () => {
  const connected = ref(false);
  const recentPunches = ref<LivePunchEvent[]>([]);
  const lastPunchAt = ref<string | null>(null);

  let socket: WebSocket | null = null;
  let reconnectTimer: number | null = null;
  let manualClose = false;

  function buildWsUrl(): string {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${proto}//${window.location.host}/ws/live-attendance`;
  }

  function connect(): void {
    if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) {
      return;
    }
    manualClose = false;

    try {
      socket = new WebSocket(buildWsUrl());
    } catch {
      scheduleReconnect();
      return;
    }

    socket.onopen = () => {
      connected.value = true;
    };

    socket.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(msg.data) as LivePunchEvent;
        if (parsed.event === 'attendance_punch') {
          recentPunches.value = [parsed, ...recentPunches.value].slice(0, MAX_RECENT_EVENTS);
          lastPunchAt.value = parsed.punched_at;
        }
      } catch {
        // Ignore non-JSON frames
      }
    };

    socket.onclose = () => {
      connected.value = false;
      socket = null;
      if (!manualClose) {
        scheduleReconnect();
      }
    };

    socket.onerror = () => {
      connected.value = false;
    };
  }

  function scheduleReconnect(): void {
    if (reconnectTimer !== null) return;
    reconnectTimer = window.setTimeout(() => {
      reconnectTimer = null;
      connect();
    }, 3500);
  }

  function disconnect(): void {
    manualClose = true;
    if (reconnectTimer !== null) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (socket) {
      socket.close();
      socket = null;
    }
    connected.value = false;
  }

  return {
    connected,
    recentPunches,
    lastPunchAt,
    connect,
    disconnect,
  };
});
