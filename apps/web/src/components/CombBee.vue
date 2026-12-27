<script setup lang="ts">
import { useId } from 'vue'

withDefaults(defineProps<{ size?: number }>(), { size: 120 })
const clipId = useId()
</script>

<template>
  <svg :width="size" :height="size * 100 / 120" viewBox="0 0 120 100" aria-hidden="true" focusable="false">
    <path d="M26 44 C22 34 18 30 12 28" stroke="#1F4A2E" stroke-width="3" fill="none" stroke-linecap="round"/>
    <circle cx="11" cy="27" r="4" fill="#FFD45C" stroke="#1F4A2E" stroke-width="2"/>
    <ellipse cx="54" cy="26" rx="15" ry="22" transform="rotate(-30 54 26)" fill="#E8F7BE" stroke="#1F4A2E" stroke-width="3"/>
    <ellipse cx="76" cy="26" rx="13" ry="19" transform="rotate(32 76 26)" fill="#D8F08F" stroke="#1F4A2E" stroke-width="3"/>
    <defs><clipPath :id="clipId"><ellipse cx="66" cy="62" rx="32" ry="24"/></clipPath></defs>
    <ellipse cx="66" cy="62" rx="32" ry="24" fill="#F2A33A"/>
    <g :clip-path="'url(#' + clipId + ')'">
      <rect x="60" y="38" width="9" height="48" fill="#1B2A1F"/>
      <rect x="78" y="38" width="9" height="48" fill="#1B2A1F"/>
    </g>
    <ellipse cx="66" cy="62" rx="32" ry="24" fill="none" stroke="#1F4A2E" stroke-width="3"/>
    <circle cx="32" cy="58" r="16" fill="#FFD45C" stroke="#1F4A2E" stroke-width="3"/>
    <path d="M23 54 q4 -4 8 0" stroke="#1B2A1F" stroke-width="2.6" fill="none" stroke-linecap="round"/>
    <path d="M23 63 q6 7 13 0" fill="#1B2A1F"/>
  </svg>
</template>
