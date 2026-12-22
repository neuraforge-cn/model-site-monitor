<template>
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">
    <path :d="paths[name]" />
  </svg>
</template>

<script setup>
defineProps({ name: { type: String, required: true } })
const paths = {
  overview: 'M3 3h7v10H3zM14 3h7v6h-7zM3 17h7v4H3zM14 13h7v8h-7z',
  services: 'M3 3h18v7H3zM3 14h18v7H3zM7 6.5h2M7 17.5h2',
  assets: 'M3 6a2 2 0 0 1 2-2h5l3 3h6a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h18',
  users: 'M13 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM2 20a7 6 0 0 1 14 0M16 4a4 4 0 0 1 0 8m2 3q4 1 4 5',
  mcp: 'M9 3h6v6H9zM2 15h6v6H2zM16 15h6v6h-6zM12 9v3M5 15v-3h14v3',
  web: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM2 12h20M12 2q-9 10 0 20 9-10 0-20',
  storage: 'M3 6a9 3.5 0 1 0 18 0 9 3.5 0 1 0-18 0ZM3 6v12c0 5 18 5 18 0V6M3 12c0 5 18 5 18 0',
  scan: 'M3 9V4h5M16 4h5v5M3 15v5h5M16 20h5v-5M2 12h20',
  home: 'M2 11 12 3l10 8M5 9v12h5v-7h4v7h5V9',
  logout: 'M10 3H4v18h6M9 12h13m-5-5 5 5-5 5',
}
</script>
