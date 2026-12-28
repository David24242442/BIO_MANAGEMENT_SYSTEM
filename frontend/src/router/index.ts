import { createRouter, createWebHistory } from 'vue-router';
import { getStoredToken } from '@/api/client';

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true, title: 'Sign In — BioTrack LAN' },
    },
    {
      path: '/',
      name: 'live-board',
      component: () => import('@/views/DashboardLiveView.vue'),
      meta: { title: 'Live Reception & Today Board — BioTrack LAN' },
    },
    {
      path: '/devices',
      name: 'devices',
      component: () => import('@/views/DevicesView.vue'),
      meta: { title: 'ZKTeco Terminals & USB Sync — BioTrack LAN' },
    },
    {
      path: '/employees',
      name: 'employees',
      component: () => import('@/views/EmployeesView.vue'),
      meta: { title: 'Staff & Biometric Templates — BioTrack LAN' },
    },
    {
      path: '/shifts',
      name: 'shifts',
      component: () => import('@/views/ShiftsRostersView.vue'),
      meta: { title: 'Shifts & Duty Rosters — BioTrack LAN' },
    },
    {
      path: '/attendance',
      name: 'attendance',
      component: () => import('@/views/AttendanceLogsView.vue'),
      meta: { title: 'Daily Attendance, Exceptions & Punches — BioTrack LAN' },
    },
    {
      path: '/leaves',
      name: 'leaves',
      component: () => import('@/views/LeavesHolidaysView.vue'),
      meta: { title: 'Leaves & Public Holidays — BioTrack LAN' },
    },
    {
      path: '/reports',
      name: 'reports',
      component: () => import('@/views/ReportsPayrollView.vue'),
      meta: { title: 'Payroll Reports & Muster Roll — BioTrack LAN' },
    },
    {
      path: '/settings',
      name: 'settings',
      component: () => import('@/views/SettingsRbacView.vue'),
      meta: { title: 'RBAC, Alerts & Audit Trail — BioTrack LAN' },
    },
  ],
});

router.beforeEach((to) => {
  const hasToken = Boolean(getStoredToken());
  if (!to.meta.public && !hasToken) {
    return { name: 'login' };
  }
  if (to.name === 'login' && hasToken) {
    return { name: 'live-board' };
  }
  return true;
});

router.afterEach((to) => {
  if (typeof to.meta.title === 'string') {
    document.title = to.meta.title;
  }
});

export default router;
