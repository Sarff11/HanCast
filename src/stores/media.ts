import { ref, computed } from 'vue'
import { defineStore } from 'pinia'
import type { MediaInfo, MediaInputState } from '@/types/media'
import { parseMediaFile, resolveBilibili } from '@/api/commands'
import { fileQueue, type QueueItem } from '@/utils/playbackQueue'

export async function resolveQueueItem(item: QueueItem): Promise<MediaInfo> {
  return item.kind === 'file' ? parseMediaFile(item.source) : resolveBilibili(item.source)
}

/** Check if URL is a Bilibili link */
function isBilibiliUrl(url: string): boolean {
  return /bilibili\.com|b23\.tv|bilibili\.tv/i.test(url)
}

/** Infer MIME type from filename extension */
function inferMime(name: string): string {
  const ext = name.split('.').pop()?.toLowerCase() ?? ''
  const map: Record<string, string> = {
    mp4: 'video/mp4', mkv: 'video/x-matroska', avi: 'video/x-msvideo',
    mov: 'video/quicktime', webm: 'video/webm', flv: 'video/x-flv',
    mp3: 'audio/mpeg', flac: 'audio/flac', wav: 'audio/wav',
    aac: 'audio/aac', ogg: 'audio/ogg', m4a: 'audio/mp4',
    jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png',
    gif: 'image/gif', webp: 'image/webp', bmp: 'image/bmp',
  }
  return map[ext] ?? 'application/octet-stream'
}

export const useMediaStore = defineStore('media', () => {
  const state = ref<MediaInputState>('idle')
  const mediaInfo = ref<MediaInfo | null>(null)
  const urlInput = ref('')
  const error = ref<string | null>(null)
  const queueItems = ref<QueueItem[]>([])
  const queueIndex = ref(0)
  let request = 0
  let browserFiles: File[] = []
  const preparedQueue = computed(() => queueItems.value.length > 1
    ? { items: [...queueItems.value], index: queueIndex.value } : undefined)

  function clearQueue() {
    request++
    browserFiles = []
    queueItems.value = []
    queueIndex.value = 0
  }

  const isReady = computed(() => state.value === 'ready' && mediaInfo.value !== null)
  const isParsing = computed(() => state.value === 'parsing')

  function reset() {
    clearQueue()
    state.value = 'idle'
    mediaInfo.value = null
    urlInput.value = ''
    error.value = null
    localFile.value = null
  }

  function setDragOver() {
    if (state.value === 'idle') {
      state.value = 'dragover'
    }
  }

  function clearDragOver() {
    if (state.value === 'dragover') {
      state.value = 'idle'
    }
  }

  function setInputChange(value: string) {
    urlInput.value = value
    if (value.trim()) {
      state.value = 'input'
    } else if (state.value === 'input') {
      state.value = 'idle'
    }
  }

  /** Store the browser File object so the component can create preview URLs */
  const localFile = ref<File | null>(null)

  function browserMedia(file: File): MediaInfo {
    return {
      media_type: 'file', uri: file.name, title: file.name,
      mime_type: file.type || inferMime(file.name), file_size: file.size,
      duration: null, thumbnail: null,
    }
  }

  async function prepare(item: QueueItem, index: number) {
    const version = ++request
    state.value = 'parsing'
    error.value = null
    try {
      const file = browserFiles.find(f => f.name === item.source)
      const result = file ? browserMedia(file) : await resolveQueueItem(item)
      if (version !== request) return
      localFile.value = file ?? null
      mediaInfo.value = result
      queueIndex.value = index
      if (item.kind === 'bilibili' && !queueItems.value.length && result.episodes?.length) {
        queueItems.value = result.episodes.map(p => ({ kind: 'bilibili', source: p.url, title: p.title }))
        queueIndex.value = result.episode_index ?? 0
      }
      state.value = 'ready'
    } catch (err) {
      if (version !== request) return
      error.value = String(err)
      state.value = mediaInfo.value ? 'ready' : 'idle'
    }
  }

  async function parseFiles(paths: string[], files: File[] = []) {
    const items = fileQueue(paths)
    if (!items.length) return
    reset()
    browserFiles = files
    if (items.length > 1) queueItems.value = items
    await prepare(items[0], 0)
  }

  async function parseFile(file: string | File) {
    return typeof file === 'string' ? parseFiles([file]) : parseFiles([file.name], [file])
  }

  async function selectEpisode(index: number) {
    const item = queueItems.value[index]
    if (!item || (index === queueIndex.value && isReady.value)) return
    await prepare(item, index)
  }

  async function parseUrl(url?: string) {
    const target = (url ?? urlInput.value).trim()
    if (!target) return
    reset()
    urlInput.value = target
    if (isBilibiliUrl(target)) {
      await prepare({ kind: 'bilibili', source: target, title: target }, 0)
      return
    }
    try {
      const parsed = new URL(target)
      const title = decodeURIComponent(parsed.pathname.split('/').pop() || '') || target
      const mime = inferMime(title)
      mediaInfo.value = {
        media_type: 'url', uri: target, title,
        mime_type: mime === 'application/octet-stream' ? '' : mime,
        file_size: null, duration: null, thumbnail: null,
      }
      state.value = 'ready'
    } catch (err) {
      error.value = String(err)
    }
  }

  /** Update thumbnail on current media info (used after video frame extraction) */
  function setThumbnail(thumb: string | null) {
    if (mediaInfo.value) {
      mediaInfo.value = { ...mediaInfo.value, thumbnail: thumb }
    }
  }

  return {
    state,
    mediaInfo,
    localFile,
    queueItems,
    queueIndex,
    preparedQueue,
    urlInput,
    error,
    isReady,
    isParsing,
    reset,
    setDragOver,
    clearDragOver,
    setInputChange,
    parseFile,
    parseFiles,
    selectEpisode,
    parseUrl,
    setThumbnail,
  }
})
