<template>
  <Teleport to="body">
    <Transition name="modal">
      <div
        v-if="open"
        class="modal"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        @click.self="emit('close')"
        @keydown.esc.stop="emit('close')"
        @keydown="trapTab"
      >
        <div ref="panel" class="modal__panel" :class="{ 'modal__panel--wide': wide }">
          <header class="modal__head">
            <div>
              <p v-if="kicker" class="page-kicker">{{ kicker }}</p>
              <h2 :id="titleId" class="modal__title">{{ title }}</h2>
            </div>
            <button class="modal__close" aria-label="Close" @click="emit('close')">
              <X :size="16" />
            </button>
          </header>
          <div class="modal__body">
            <slot />
          </div>
          <footer v-if="$slots.actions" class="modal__foot">
            <slot name="actions" />
          </footer>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup lang="ts">
import { nextTick, onMounted, ref, useId, watch, onUnmounted } from 'vue'
import { X } from '@lucide/vue'

const props = defineProps<{ open: boolean; title: string; kicker?: string; wide?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const panel = ref<HTMLElement | null>(null)
const titleId = useId()
let returnFocus: HTMLElement | null = null

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

const trapTab = (e: KeyboardEvent) => {
  if (e.key !== 'Tab') return
  const nodes = panel.value?.querySelectorAll<HTMLElement>(FOCUSABLE)
  if (!nodes?.length) return
  const first = nodes[0]!
  const last = nodes[nodes.length - 1]!
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault()
    last.focus()
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault()
    first.focus()
  }
}

const lock = (on: boolean) => {
  if (import.meta.client) document.body.classList.toggle('is-locked', on)
}

const onOpen = async (open: boolean) => {
  lock(open)
  if (open) {
    returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    await nextTick()
    const first = panel.value?.querySelector<HTMLElement>(
      'input, textarea, select, button:not(.modal__close)',
    )
    ;(first ?? panel.value)?.focus()
  } else {
    returnFocus?.focus()
    returnFocus = null
  }
}

watch(() => props.open, onOpen)
onMounted(() => {
  if (props.open) void onOpen(true)
})

onUnmounted(() => lock(false))
</script>

<style scoped>
.modal {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
  display: grid;
  place-items: center;
  padding: 16px;
  background: var(--scrim);
}
.modal__panel {
  width: 100%;
  max-width: 440px;
}
.modal__panel--wide {
  max-width: 920px;
}
.modal__panel {
  max-height: calc(100vh - 32px);
  max-height: calc(100dvh - 32px);
  overflow-y: auto;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  box-shadow: var(--shadow-lg);
}
.modal__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 20px 20px 0;
}
.modal__title {
  font-family: var(--font-display);
  font-size: 22px;
  line-height: 28px;
  font-weight: 600;
}
.modal__close {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  flex-shrink: 0;
  border: 1px solid transparent;
  border-radius: var(--r-3);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition:
    color var(--dur-1) var(--ease),
    background-color var(--dur-1) var(--ease);
}
.modal__close:hover {
  color: var(--text);
  background: var(--elevated);
}
.modal__body {
  padding: 16px 20px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.modal__foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  padding: 0 20px 20px;
}

.modal-enter-active,
.modal-leave-active {
  transition: opacity var(--dur-2) var(--ease);
}
.modal-enter-active .modal__panel,
.modal-leave-active .modal__panel {
  transition: opacity var(--dur-2) var(--ease);
}
.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}
.modal-enter-from .modal__panel,
.modal-leave-to .modal__panel {
  opacity: 0;
}
</style>
