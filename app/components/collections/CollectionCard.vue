<template>
  <article class="shelf">
    <NuxtLink :to="`/collections/${collection.id}`" class="shelf__cover" :aria-label="`Open ${collection.name}`">
      <img v-if="collection.coverUrl && !coverBroken" :src="collection.coverUrl" :alt="collection.name" loading="lazy" @error="onCoverError" />
      <div v-else class="shelf__cover-empty"><FolderKanban :size="20" /></div>
      <span class="shelf__code slug">{{ collectionNo(collection.id) }}</span>
    </NuxtLink>
    <div class="shelf__body">
      <h3 class="shelf__name">
        <NuxtLink :to="`/collections/${collection.id}`">{{ collection.name }}</NuxtLink>
      </h3>
      <p v-if="collection.description" class="shelf__desc">{{ formatDescription(collection.description) }}</p>
      <p class="shelf__count">
        {{ collection.screenshotIds.length }} cuts
        <span v-if="collection.visibility === 'private'" class="shelf__private">
          <Lock :size="11" aria-hidden="true" />
          Private
        </span>
      </p>
      <div v-if="$slots.actions" class="shelf__actions">
        <slot name="actions" />
      </div>
    </div>
  </article>
</template>

<script setup lang="ts">
import { FolderKanban, Lock } from '@lucide/vue'
import { ref, watch } from 'vue'
import type { Collection } from '~/services/api/types'
import { collectionNo } from '~/utils/catalog'
import { formatDescription } from '~/utils/description'

const props = defineProps<{ collection: Collection }>()

const coverBroken = ref(false)
watch(
  () => [props.collection.id, props.collection.coverUrl] as const,
  () => {
    coverBroken.value = false
  },
)
function onCoverError() {
  coverBroken.value = true
}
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
  border-radius: var(--radius-plate);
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
  font-weight: 600;
  letter-spacing: 0;
  overflow-wrap: anywhere;
}
.shelf__desc {
  font-size: 12px;
  line-height: 17px;
  color: var(--text-2);
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  white-space: pre-line;
}
.shelf__count {
  margin-top: 4px;
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 14px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.shelf__private {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-left: 8px;
  color: var(--text-2);
}
.shelf__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}
/* Card actions are slot content from the page, so they carry its scope id. */
@media (hover: none) {
  .shelf__actions :deep(.btn) {
    height: 44px;
  }
}
</style>
