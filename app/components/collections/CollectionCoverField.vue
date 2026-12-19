<template>
  <div class="cover-field" role="group" :aria-labelledby="labelId">
    <div class="cover-field__head">
      <span :id="labelId" class="cover-field__label">Cover image</span>
      <p :id="hintId" class="cover-field__hint">
        PNG, JPG, WebP or GIF up to {{ maxUploadSizeMb }} MB. Shown 3:2 on the collection card.
      </p>
    </div>

    <div class="cover-field__preview">
      <img v-if="hasPreview" :src="previewSrc" :alt="previewAlt" @error="previewFailed = true" />
      <div v-else class="cover-field__empty" aria-hidden="true">
        <ImagePlus :size="24" />
        <span class="cover-field__empty-text">No cover selected</span>
      </div>
    </div>

    <input
      ref="fileInput"
      type="file"
      accept="image/*"
      hidden
      :disabled="disabled"
      @change="onFileChange"
    />

    <div class="cover-field__controls">
      <button
        type="button"
        class="btn cover-field__btn"
        :disabled="disabled"
        :aria-describedby="error ? `${errorId} ${hintId}` : hintId"
        @click="pickFile"
      >
        <Upload :size="16" />
        {{ hasCover ? 'Replace cover' : 'Upload cover' }}
      </button>
      <button
        v-if="showRemove"
        type="button"
        class="btn btn--ghost btn--danger cover-field__btn"
        :disabled="disabled"
        @click="onRemove"
      >
        <Trash2 :size="16" />
        Remove cover
      </button>
    </div>

    <p v-if="modelValue" class="cover-field__file">
      <span class="cover-field__file-name" :title="modelValue.name">{{ modelValue.name }}</span>
      <span class="cover-field__file-size">{{ formatSize(modelValue.size) }}</span>
    </p>
    <p v-if="remove" class="cover-field__note">Will remove the current cover when saved.</p>
    <p v-if="error" :id="errorId" class="cover-field__error" role="alert">{{ error }}</p>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { ImagePlus, Trash2, Upload } from '@lucide/vue'

const props = withDefaults(
  defineProps<{
    modelValue: File | null
    existingUrl?: string
    remove?: boolean
    disabled?: boolean
  }>(),
  {
    existingUrl: '',
    remove: false,
    disabled: false,
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: File | null]
  'update:remove': [value: boolean]
}>()

const runtimeConfig = useRuntimeConfig()
const maxUploadSizeMb = Number(runtimeConfig.public.maxUploadSizeMb) || 50
const maxUploadBytes = maxUploadSizeMb * 1024 * 1024

const uid = useId()
const labelId = `${uid}-label`
const hintId = `${uid}-hint`
const errorId = `${uid}-error`

const fileInput = ref<HTMLInputElement | null>(null)
const objectUrl = ref('')
const previewFailed = ref(false)
const error = ref('')

watch(
  () => props.modelValue,
  (file, _previous, onCleanup) => {
    objectUrl.value = ''
    if (!file) return
    const url = URL.createObjectURL(file)
    objectUrl.value = url
    onCleanup(() => URL.revokeObjectURL(url))
  },
  { immediate: true },
)

const previewSrc = computed(() => {
  if (props.modelValue) return objectUrl.value
  if (!props.remove && props.existingUrl) return props.existingUrl
  return ''
})

watch(previewSrc, () => {
  previewFailed.value = false
})

watch(
  () => props.existingUrl,
  () => {
    error.value = ''
  },
)

const hasPreview = computed(() => Boolean(previewSrc.value) && !previewFailed.value)
const previewAlt = computed(() =>
  props.modelValue ? `Preview of ${props.modelValue.name}` : 'Current cover',
)
const hasCover = computed(() => Boolean(props.modelValue || (props.existingUrl && !props.remove)))
const showRemove = computed(() => hasCover.value)

const formatSize = (bytes: number) => {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(2)} MB`
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`
  return `${bytes} B`
}

const pickFile = () => {
  if (props.disabled) return
  fileInput.value?.click()
}

const onFileChange = (event: Event) => {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  // Reset so picking the same file again still fires a change event.
  input.value = ''
  if (!file || props.disabled) return

  error.value = ''
  if (!file.type.startsWith('image/')) {
    error.value = 'Choose an image file such as PNG, JPG, WebP or GIF.'
    return
  }
  if (file.size > maxUploadBytes) {
    error.value = `Image is larger than ${maxUploadSizeMb} MB. Choose a smaller file.`
    return
  }

  previewFailed.value = false
  emit('update:modelValue', file)
  emit('update:remove', false)
}

const onRemove = () => {
  if (props.disabled) return
  error.value = ''
  emit('update:modelValue', null)
  emit('update:remove', Boolean(props.existingUrl))
}
</script>

<style scoped>
.cover-field {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}
.cover-field__head {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.cover-field__label {
  font-size: 11px;
  font-weight: 500;
  line-height: 14px;
  color: var(--text-muted);
}
.cover-field__hint {
  font-size: 11px;
  line-height: 15px;
  color: var(--text-muted);
}
.cover-field__preview {
  position: relative;
  width: 100%;
  /* Keeps 3:2 while the modal scrolls inside a short landscape viewport. */
  max-width: min(100%, 66vh);
  aspect-ratio: 3 / 2;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--radius-plate);
  background: var(--elevated);
}
.cover-field__preview img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.cover-field__empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  height: 100%;
  color: var(--text-muted);
}
.cover-field__empty-text {
  font-size: 11px;
  font-weight: 500;
  line-height: 14px;
}
.cover-field__controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.cover-field__btn {
  min-height: 44px;
  height: auto;
  padding: 0 16px;
}
.cover-field__file {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 14px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.cover-field__file-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cover-field__file-size {
  flex-shrink: 0;
}
.cover-field__note {
  font-size: 12px;
  line-height: 16px;
  color: var(--text-2);
}
.cover-field__error {
  color: var(--danger);
  font-size: 11px;
  line-height: 15px;
}
</style>
