<template>
  <div class="password-field">
    <input
      v-bind="$attrs"
      :id="id"
      v-model="model"
      :type="revealed ? 'text' : 'password'"
      class="field password-field__input"
      :name="name"
      :autocomplete="autocomplete"
      :placeholder="placeholder"
      :required="required"
      :disabled="disabled"
      :aria-invalid="ariaInvalid"
      :aria-describedby="ariaDescribedby"
    />
    <button
      type="button"
      class="password-field__toggle"
      :aria-label="revealed ? 'Hide password' : 'Show password'"
      :aria-pressed="revealed"
      :disabled="disabled"
      @mousedown="onToggleMouseDown"
      @click="revealed = !revealed"
    >
      <EyeOff v-if="revealed" :size="16" aria-hidden="true" />
      <Eye v-else :size="16" aria-hidden="true" />
    </button>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { Eye, EyeOff } from '@lucide/vue'

// `aria-*` attributes belong on the input, not on the wrapper this component renders.
defineOptions({ inheritAttrs: false })

defineProps<{
  id?: string
  name?: string
  autocomplete?: string
  placeholder?: string
  required?: boolean
  disabled?: boolean
  ariaDescribedby?: string
  ariaInvalid?: boolean
}>()

const model = defineModel<string>({ default: '' })
const revealed = ref(false)

// A click on the toggle would move focus off the input and swallow the next
// keystrokes; keeping the caret in the field lets a mouse reveal read as a peek.
const onToggleMouseDown = (event: MouseEvent) => event.preventDefault()
</script>

<style scoped>
.password-field {
  position: relative;
  display: block;
  min-width: 0;
}
.password-field__input {
  width: 100%;
  /* Clears the toggle so long passwords never run under the icon. */
  padding-right: 44px;
}
.password-field__toggle {
  position: absolute;
  top: 0;
  right: 0;
  display: grid;
  place-items: center;
  width: 40px;
  height: 100%;
  padding: 0;
  border: none;
  border-radius: 0 var(--radius-field) var(--radius-field) 0;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.password-field__toggle:hover:not(:disabled) {
  background: var(--raised);
  color: var(--text);
}
/* Revealed is a state, not just an icon swap. */
.password-field__toggle[aria-pressed='true'] {
  color: var(--accent);
}
.password-field__toggle:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
@media (hover: none) {
  /* 44px square: the field is 40px tall, so the target bleeds 2px past it. */
  .password-field__toggle {
    top: -2px;
    width: 44px;
    height: calc(100% + 4px);
  }
}
</style>
