<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useCastStore } from '@/stores/cast'

const { t } = useI18n()
const castStore = useCastStore()
const queue = computed(() => castStore.focusedQueue)
const busy = computed(() => castStore.focusedQueueBusy || castStore.isStopping)

function onAutoPlayChange(event: Event) {
  castStore.setQueueAutoPlay((event.target as HTMLInputElement).checked)
}

function onEpisodeChange(event: Event) {
  const index = Number((event.target as HTMLSelectElement).value)
  if (Number.isInteger(index)) castStore.playEpisode(index)
}
</script>

<template>
  <section v-if="queue" class="queue-controls" :aria-label="t('queue.title')" :aria-busy="queue.busy">
    <div class="queue-controls__row">
      <span aria-live="polite">
        {{ queue.busy ? t('queue.loading') : t('queue.progress', { current: queue.index + 1, total: queue.items.length }) }}
      </span>
      <label>
        <input type="checkbox" :checked="queue.autoPlay" :disabled="busy" @change="onAutoPlayChange" />
        {{ t('queue.autoPlay') }}
      </label>
    </div>
    <div class="queue-controls__row">
      <label class="queue-controls__select-label">
        <span>{{ t('queue.select') }}</span>
        <select :value="queue.index" :disabled="busy" @change="onEpisodeChange">
          <option v-for="(item, index) in queue.items" :key="item.source" :value="index">
            {{ index + 1 }}. {{ item.title }}
          </option>
        </select>
      </label>
    </div>
    <div class="queue-controls__row">
      <button :disabled="busy || queue.index === 0" @click="castStore.previousEpisode()">
        {{ t('queue.previous') }}
      </button>
      <button class="queue-controls__next" :disabled="busy || !castStore.hasNextEpisode"
        :title="queue.items[queue.index + 1]?.title" @click="castStore.nextEpisode()">
        {{ t('queue.next') }}
      </button>
    </div>
    <small v-if="queue.error" role="alert">{{ t('queue.nextFailed') }}</small>
  </section>
</template>

<style scoped>
.queue-controls {
  width: 100%;
  padding: 4px 14px 8px;
  font-size: 12px;
  color: var(--text-secondary);
}
.queue-controls__row, .queue-controls label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.queue-controls label { cursor: pointer; }
.queue-controls__select-label { flex: 1; }
.queue-controls__select-label span { flex: 0 0 auto; }
.queue-controls select {
  min-width: 0;
  flex: 1;
  border: 1px solid var(--border);
  border-radius: var(--r-md);
  background: var(--surface-2, var(--surface));
  color: var(--text-primary);
  padding: 6px 8px;
  font: inherit;
}
.queue-controls select:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.queue-controls input { accent-color: var(--primary); }
.queue-controls button {
  flex: 1;
  margin-top: 8px;
  border-radius: var(--r-md);
  padding: 7px 4px;
  cursor: pointer;
  color: var(--text-primary);
  border: 1px solid var(--border);
  background: var(--bg-secondary);
  font-weight: 500;
}
.queue-controls .queue-controls__next {
  background: var(--primary);
  border-color: transparent;
  color: white;
}
.queue-controls button:hover:enabled { filter: brightness(.94); }
.queue-controls button:disabled { opacity: .48; cursor: default; }
.queue-controls small {
  display: block;
  margin-top: 6px;
  color: var(--status-error, #dc2626);
  text-align: center;
}
</style>
