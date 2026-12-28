<script setup lang="ts">
import { computed } from 'vue';
import { useRoute, RouterView } from 'vue-router';
import AppShell from '@/components/AppShell.vue';

const route = useRoute();
const isPublicRoute = computed(() => Boolean(route.meta.public));
</script>

<template>
  <RouterView v-if="isPublicRoute" />
  <AppShell v-else>
    <RouterView />
  </AppShell>
</template>
