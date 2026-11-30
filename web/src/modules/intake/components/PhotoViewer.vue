<template>
  <div class="photo-viewer">
    <div v-if="!images.length" class="photo-empty">手动录入，没有照片</div>
    <template v-else>
      <div class="photo-main">
        <a-spin v-if="!urls[current]" />
        <a-image v-else :key="urls[current]" :src="urls[current]" :alt="`单据照片第 ${current + 1} 页`" />
      </div>
      <div v-if="images.length > 1" class="thumbs">
        <button v-for="(image, index) in images" :key="image.id" type="button" class="thumb"
          :class="{ active: index === current }" :aria-label="`第 ${index + 1} 页`" @click="current = index">
          <img v-if="urls[index]" :src="urls[index]" alt="">
          <span v-else>{{ index + 1 }}</span>
        </button>
      </div>
      <p class="photo-hint">点击照片可放大、旋转查看</p>
    </template>
  </div>
</template>

<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import { intakeApi } from '../api.js'

const props = defineProps({
  jobId: { type: Number, required: true },
  images: { type: Array, default: () => [] },
})
const urls = ref([])
const current = ref(0)

function release() {
  urls.value.forEach(url => url && URL.revokeObjectURL(url))
  urls.value = []
}

watch(() => [props.jobId, props.images.map(image => image.id).join()], async () => {
  release()
  current.value = 0
  const jobId = props.jobId
  urls.value = props.images.map(() => '')
  await Promise.all(props.images.map(async (image, index) => {
    try {
      const blob = await intakeApi.image(jobId, image.id)
      if (props.jobId === jobId) urls.value[index] = URL.createObjectURL(blob)
    } catch {
      // 拦截器已提示
    }
  }))
}, { immediate: true })

onBeforeUnmount(release)
</script>

<style scoped>
.photo-viewer { display: flex; flex-direction: column; gap: 8px; }
.photo-main {
  display: flex; align-items: center; justify-content: center; min-height: 240px; background: #f2f4f7;
  border-radius: 8px; overflow: hidden;
}
.photo-main :deep(.ant-image) { width: 100%; }
.photo-main :deep(img) { width: 100%; max-height: 70vh; object-fit: contain; cursor: zoom-in; }
.thumbs { display: flex; gap: 6px; flex-wrap: wrap; }
.thumb { width: 56px; height: 56px; padding: 0; border: 2px solid transparent; border-radius: 6px; overflow: hidden; background: #f2f4f7; cursor: pointer; }
.thumb.active { border-color: #1677ff; }
.thumb img { width: 100%; height: 100%; object-fit: cover; }
.photo-hint { margin: 0; font-size: 12px; color: #98a2b3; }
.photo-empty { padding: 32px 0; text-align: center; color: #98a2b3; background: #f9fafb; border-radius: 8px; }
</style>
