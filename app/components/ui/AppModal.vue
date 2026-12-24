<template>
  <Teleport to="body">
    <Transition name="modal">
      <div
        v-if="open"
        class="modal"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-describedby="describedById || undefined"
        @click.self="emit('close')"
        @keydown.esc.stop="emit('close')"
        @keydown="trapTab"
      >
        <div
          ref="panel"
          class="modal__panel"
          :class="{ 'modal__panel--wide': wide }"
          tabindex="-1"
        >
          <header class="modal__head">
            <div class="modal__head-text">
              <p v-if="kicker" class="page-kicker">{{ kicker }}</p>
              <h2 :id="titleId" class="modal__title">{{ title }}</h2>
            </div>
            <button class="modal__close" type="button" aria-label="Close" @click="emit('close')">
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

const props = defineProps<{
  open: boolean
  title: string
  kicker?: string
  wide?: boolean
  /** Id of the element describing the dialog (announced with the title). */
  describedById?: string
}>()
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
  const active = document.activeElement
  // The panel itself can hold focus (nothing to type into): it counts as the
  // start of the trap, or Shift+Tab would slip out behind the dialog.
  if (e.shiftKey && (active === first || active === panel.value)) {
    e.preventDefault()
    last.focus()
  } else if (!e.shiftKey && active === last) {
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
    const first =
      panel.value?.querySelector<HTMLElement>('input, textarea, select, button:not(.modal__close)') ??
      // Nothing to type into: focus the panel itself so keydown (Esc, Tab trap)
      // still lands inside the dialog instead of on <body>.
      panel.value
    first?.focus()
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
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  padding-bottom: calc(16px + env(safe-area-inset-bottom));
  background: var(--scrim);
}
.modal__panel {
  /* Room for the panel is whatever the viewport has left over the padding —
     dvh, not vh, so a mobile browser's collapsing toolbar never pushes the
     footer off screen. */
  max-height: calc(100vh - 32px);
  max-height: calc(100dvh - 32px - env(safe-area-inset-bottom));
  width: 100%;
  max-width: 440px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  box-shadow: var(--shadow-lg);
}
.modal__panel--wide {
  max-width: 920px;
}
/* Programmatic focus target: it takes focus so Tab stays in the dialog, but the
   ring only shows when the keyboard opened it. */
.modal__panel:focus-visible {
  outline: none;
  box-shadow: var(--shadow-lg), 0 0 0 2px var(--accent);
}
.modal__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-shrink: 0;
  padding: 20px 20px 0;
}
.modal__head-text {
  min-width: 0;
}
.modal__title {
  font-family: var(--font-display);
  font-size: 22px;
  line-height: 28px;
  font-weight: 600;
  overflow-wrap: anywhere;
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
/* The body scrolls; the head and the actions stay put. */
.modal__body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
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
  flex-shrink: 0;
  padding: 0 20px 20px;
}

@media (hover: none) {
  .modal__close {
    width: 44px;
    height: 44px;
    margin: -2px -2px 0 0;
  }
}

@media (max-width: 479px) {
  .modal__head {
    padding: 16px 16px 0;
  }
  .modal__body {
    padding: 12px 16px;
  }
  /* Stack the actions full width so two buttons never squeeze each other. */
  .modal__foot {
    padding: 0 16px 16px;
  }
  .modal__foot :deep(.btn) {
    flex: 1 1 auto;
  }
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
