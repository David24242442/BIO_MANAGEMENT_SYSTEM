<script setup lang="ts">
import { computed } from 'vue';
import { statusBadgeVariant } from '@/utils/formatters';

const props = defineProps<{
  status: string;
  label?: string;
}>();

const badgeClass = computed(() => `badge badge-${statusBadgeVariant(props.status)}`);
const displayText = computed(() => props.label ?? props.status.replace(/_/g, ' '));
</script>

<template>
  <span :class="badgeClass">{{ displayText }}</span>
</template>
