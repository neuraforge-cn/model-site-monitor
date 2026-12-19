<template>
  <router-view />
</template>

<script setup>
</script>

<style>
html,
body,
#app {
  min-height: 100%;
  height: 100%;
}
body {
  margin: 0;
  background: #f5f5f5;
  color: rgba(0, 0, 0, 0.88);
  font-family: "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  -webkit-text-size-adjust: 100%;
}

::selection {
  background: #bae0ff;
  color: rgba(0, 0, 0, 0.88);
}
</style>
