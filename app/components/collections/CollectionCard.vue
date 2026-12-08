<template>
  <article class="shelf">
    <div class="shelf__cover">
      <img v-if="collection.coverUrl" :src="collection.coverUrl" :alt="collection.name" loading="lazy" />
      <div v-else class="shelf__cover-empty"><FolderKanban :size="20" /></div>
      <span class="shelf__code">{{ collectionNo(collection.id) }}</span>
    </div>
    <div class="shelf__body">
      <h3 class="shelf__name">{{ collection.name }}</h3>
      <p v-if="collection.description" class="shelf__desc">{{ collection.description }}</p>
      <p class="shelf__count">{{ collection.screenshotIds.length }} frames</p>
      <div v-if="$slots.actions" class="shelf__actions">
        <slot name="actions" />
      </div>
    </div>
  </article>
</template>

<script setup lang="ts">
import { FolderKanban } from '@lucide/vue'
import type { Collection } from '~/services/api/types'
import { collectionNo } from '~/utils/catalog'

defineProps<{ collection: Collection }>()
</script>

<style scoped>
.shelf {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.shelf__cover {
  position: relative;
  aspect-ratio: 3 / 2;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  background: var(--elevated);
}
.shelf__cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.shelf__cover-empty {
  display: grid;
  place-items: center;
  height: 100%;
  color: var(--text-muted);
}
.shelf__code {
  position: absolute;
  top: 8px;
  left: 8px;
  padding: 2px 6px;
  border-radius: var(--r-1);
  background: rgba(20, 21, 17, 0.72);
  color: #ece7da;
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 14px;
  letter-spacing: 0.04em;
}
.shelf__body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 2px 0;
}
.shelf__name {
  font-family: var(--font-display);
  font-size: 18px;
  line-height: 22px;
  font-weight: 500;
  letter-spacing: -0.01em;
}
.shelf__desc {
  font-size: 12px;
  line-height: 17px;
  color: var(--text-2);
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.shelf__count {
  margin-top: 4px;
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 14px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.shelf__actions {
  display: flex;
  gap: 6px;
  margin-top: 8px;
}
</style>
