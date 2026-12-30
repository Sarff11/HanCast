import { ref, computed, reactive, watch } from 'vue'
import { defineStore } from 'pinia'
import type { CastState, CastSession } from '@/types/cast'
import { createSession } from '@/types/cast'
import type { UnlistenFn } from '@tauri-apps/api/event'
import { resolveQueueItem } from '@/stores/media'
import { hasPlaybackEnded, updatePlaybackEvidence, type PlaybackEvidence, type QueueItem } from '@/utils/playbackQueue'
import {
  getCastState,
  getCastUrl,
  startCast as apiStartCast,
  stopCast as apiStopCast,
  pauseCast as apiPauseCast,
  resumeCast as apiResumeCast,
  seekCast as apiSeekCast,
  setVolume as apiSetVolume,
  setMute as apiSetMute,
  selectXszEpisode as apiSelectXszEpisode,
  setXszAutoPlay as apiSetXszAutoPlay,
  getAutostart,
} from '@/api/commands'

/** Parse "HH:MM:SS" to total seconds */
function parseTimeToSeconds(time: string): number {
  if (!time) return 0
  const parts = time.split(':').map(Number)
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2]
  if (parts.length === 2) return parts[0] * 60 + parts[1]
  return parts[0] || 0
}

export const useCastStore = defineStore('cast', () => {
  // ── Multi-device sessions ──
  const sessions = ref<Record<string, CastSession>>({})
  const focusedDeviceId = ref<string | null>(null)
  const pending = reactive(new Map<string, symbol>())
  const stopping = ref(0)
  const loading = computed(() => pending.size > 0 || stopping.value > 0)
  interface DeviceQueue {
    items: QueueItem[]
    index: number
    autoPlay: boolean
    busy: boolean
    evidence: PlaybackEvidence | null
    error: string | null
    xsz?: { show: string }
  }
  const queues = ref<Record<string, DeviceQueue>>({})
  const hasQueue = (id: string) => !!queues.value[id]
  const focusedQueue = computed(() => focusedDeviceId.value ? queues.value[focusedDeviceId.value] ?? null : null)
  const focusedQueueBusy = computed(() => !!focusedQueue.value?.busy ||
    (!!focusedDeviceId.value && pending.has(focusedDeviceId.value)))
  const hasNextEpisode = computed(() => !!focusedQueue.value && focusedQueue.value.index + 1 < focusedQueue.value.items.length)

  function clearQueue(id: string) {
    pending.delete(id)
    delete queues.value[id]
  }

  function advanceOnEnd(id: string, status: string): boolean {
    const queue = queues.value[id]
    if (queue?.xsz) return false
    if (!queue?.autoPlay || queue.busy || queue.error || queue.index + 1 >= queue.items.length) return false
    if (!hasPlaybackEnded(queue.evidence, status, Date.now())) return false
    queue.evidence = null
    stopSim(id)
    updateSession(id, { status: 'stopped' })
    void nextEpisode(id)
    return true
  }
  let pollTimer: ReturnType<typeof setInterval> | null = null

  // ── Progress simulation timers ──
  // Key: deviceId, Value: timer that increments position every second
  const simTimers: Record<string, ReturnType<typeof setInterval>> = {}

  // ── Embedded controller modal state ──
  const showController = ref(false)

  // ── Autostart prompt state ──
  const showAutostartPrompt = ref(false)

  // ── Computed: active session helpers ──
  const activeDeviceIds = computed(() =>
    Object.keys(sessions.value).filter(id =>
      ['connecting', 'playing', 'paused'].includes(sessions.value[id].status)
    )
  )

  const isCasting = computed(() => activeDeviceIds.value.length > 0)

  /** Get the session currently shown in the controller */
  const focusedSession = computed<CastSession | null>(() => {
    const id = focusedDeviceId.value
    return id ? (sessions.value[id] ?? null) : null
  })

  /** Backward-compat: castState looks like the old single-device state */
  const castState = computed<CastState>(() => {
    const s = focusedSession.value
    if (s) return {
      status: s.status,
      device_id: s.device_id,
      device_name: s.device_name,
      media: s.media,
      position: s.position,
      volume: s.volume,
      is_muted: s.is_muted,
      positionTime: s.positionTime,
      durationTime: s.durationTime,
    }
    return {
      status: 'idle',
      device_id: null,
      media: null,
      position: 0,
      volume: 80,
      is_muted: false,
      positionTime: '00:00:00',
      durationTime: '00:00:00',
    }
  })

  const isIdle = computed(() => castState.value.status === 'idle')
  const isPlaying = computed(() => castState.value.status === 'playing')
  const durationSeconds = computed(() => parseTimeToSeconds(castState.value.durationTime))
  const positionSeconds = computed(() => castState.value.position)

  // ── Session helpers ──
  function getSession(deviceId: string): CastSession | undefined {
    return sessions.value[deviceId]
  }

  function updateSession(deviceId: string, updates: Partial<CastSession>) {
    const existing = sessions.value[deviceId]
    if (!existing) return
    sessions.value = {
      ...sessions.value,
      [deviceId]: { ...existing, ...updates },
    }
  }

  function removeSession(deviceId: string) {
    clearQueue(deviceId)
    stopSim(deviceId)
    const { [deviceId]: _, ...rest } = sessions.value
    sessions.value = rest
    if (focusedDeviceId.value === deviceId) {
      // User explicitly stopped this device → clear focus and hide controller
      // Do NOT auto-switch to another device; user can manually open another controller
      focusedDeviceId.value = null
      showController.value = false
    }
  }

  // ── Local state updates (for immediate visual feedback) ──
  function setLocalVolume(volume: number) {
    const id = focusedDeviceId.value
    if (id) updateSession(id, { volume })
  }

  // ── Controller ──
  function openController(deviceId?: string) {
    if (deviceId) focusedDeviceId.value = deviceId
    showController.value = true
  }

  function minimizeController() {
    showController.value = false
  }

  function restoreController(deviceId?: string) {
    if (deviceId) focusedDeviceId.value = deviceId
    showController.value = true
  }

  async function setControllerAlwaysOnTop(enabled: boolean) {
    if (!window.__TAURI_INTERNALS__) return
    try {
      const { getCurrentWindow } = await import('@tauri-apps/api/window')
      await getCurrentWindow().setAlwaysOnTop(enabled)
    } catch {
      // 浏览器预览或旧版运行时没有窗口置顶能力时保持原行为。
    }
  }

  watch(showController, enabled => {
    void setControllerAlwaysOnTop(enabled)
  })

  // VLC 使用独立窗口播放视频。小柿子队列到达时，把 HanCast 控制栏
  // 带到前台，避免控制栏被 VLC 窗口挡住。
  async function focusControllerWindow() {
    if (!window.__TAURI_INTERNALS__) return
    try {
      const { invoke } = await import('@tauri-apps/api/core')
      await invoke('focus_controller_window')
    } catch {
      // 浏览器预览或旧版运行时没有窗口控制能力时保持原行为。
    }
  }

  // ── Fetch state (on mount) ──
  const unlistenFns: UnlistenFn[] = []

  async function fetchState() {
    try {
      const state = await getCastState()
      // If backend returns a session, merge into existing sessions
      // But skip if a session with this device_id is already 'connecting'
      // (i.e. startCast already created it and is still awaiting apiStartCast)
      if (state.device_id && state.status !== 'idle') {
        const existing = sessions.value[state.device_id]
        if (!existing || existing.status !== 'connecting') {
          sessions.value = {
            ...sessions.value,
            [state.device_id]: {
              device_id: state.device_id,
              device_name: state.device_name ?? state.device_id,
              status: state.status,
              media: state.media,
              position: state.position,
              volume: state.volume,
              is_muted: state.is_muted,
              positionTime: state.positionTime,
              durationTime: state.durationTime,
            },
          }
        }
        if (!focusedDeviceId.value) focusedDeviceId.value = state.device_id
      }
    } catch (err) {
      console.error('Failed to get cast state:', err)
    }
  }

  // ── Polling (iterates all active sessions) ──
  function startPolling() {
    if (pollTimer) return
    pollTimer = setInterval(async () => {
      const ids = activeDeviceIds.value
      if (ids.length === 0) {
        stopPolling()
        return
      }
      const statusMap: Record<string, CastSession['status']> = {
        PLAYING: 'playing',
        PAUSED: 'paused',
        STOPPED: 'stopped',
      }
      for (const id of ids) {
        const queueAtPoll = queues.value[id]
        try {
          const info = await getCastUrl(id)
          // 这里读到的是缓存，不能重新计时或触发续播。
          if (queueAtPoll !== queues.value[id] || queueAtPoll?.busy || pending.has(id)) continue
          const session = sessions.value[id]
          if (!session) continue
          const newStatus = statusMap[info.status] ?? session.status
          const updates: Partial<CastSession> = {}

          // Status: only upgrade (connecting→playing, paused→playing)
          // Never downgrade playing/paused→stopped from polling alone
          // (events are the source of truth for status)
          if (newStatus !== session.status && !(session.status === 'playing' || session.status === 'paused')) {
            updates.status = newStatus
          }

          // Position/duration: update from polling, but skip if values are
          // all-zero while session is playing (getCastUrl returns stale data)
          const posSec = info.position ? parseTimeToSeconds(info.position) : 0
          const durSec = info.duration ? parseTimeToSeconds(info.duration) : 0
          const pollingDataInvalid = posSec === 0 && durSec === 0 && (session.status === 'playing' || session.status === 'paused')
          if (!pollingDataInvalid) {
            if (info.position) {
              // Take the larger value — simulation may have advanced past polling
              // This ensures progress never goes backward
              const maxPos = Math.max(posSec, session.position)
              updates.position = maxPos
              updates.positionTime = formatSecondsToTime(maxPos)
            }
            if (info.duration) {
              updates.durationTime = info.duration
            }
          }

          if (Object.keys(updates).length > 0) {
            updateSession(id, updates)
          }

          // NOTE: polling never schedules removeSession — STOPPED is handled by cast_state_changed events only
        } catch {
          // Device may have gone offline
        }
      }
    }, 1000)
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer)
      pollTimer = null
    }
  }

  // ── Progress simulation (frontend-side position increment) ──
  function startSim(deviceId: string) {
    // Already simulating for this device
    if (simTimers[deviceId]) return
    simTimers[deviceId] = setInterval(() => {
      const session = sessions.value[deviceId]
      if (!session || session.status !== 'playing') {
        stopSim(deviceId)
        return
      }
      // Increment position by 1 second
      const newPosition = session.position + 1
      // Cap at duration if known
      const dur = parseTimeToSeconds(session.durationTime)
      if (dur > 0 && newPosition >= dur) {
        stopSim(deviceId)
        return
      }
      updateSession(deviceId, {
        position: newPosition,
        positionTime: formatSecondsToTime(newPosition),
      })
    }, 1000)
  }

  function stopSim(deviceId: string) {
    if (simTimers[deviceId]) {
      clearInterval(simTimers[deviceId])
      delete simTimers[deviceId]
    }
  }

  function stopAllSim() {
    for (const id of Object.keys(simTimers)) {
      clearInterval(simTimers[id])
      delete simTimers[id]
    }
  }

  /** Format total seconds back to "HH:MM:SS" */
  function formatSecondsToTime(seconds: number): string {
    const h = Math.floor(seconds / 3600)
    const m = Math.floor((seconds % 3600) / 60)
    const s = Math.floor(seconds % 60)
    const hh = String(h).padStart(2, '0')
    const mm = String(m).padStart(2, '0')
    const ss = String(s).padStart(2, '0')
    return `${hh}:${mm}:${ss}`
  }

  // ── Cast actions ──
  async function startCast(
    deviceId: string, mediaUri: string,
    mediaInfo?: { title?: string; mime_type?: string; thumbnail?: string | null },
    queue?: { items: QueueItem[]; index: number; autoPlay?: boolean },
    switching = false,
  ): Promise<boolean> {
    const request = Symbol()
    pending.set(deviceId, request)
    try {
      await apiStartCast(deviceId, mediaUri, mediaInfo?.mime_type)
      if (pending.get(deviceId) !== request) return false
      if (queue && queue.items.length > 1) {
        queues.value[deviceId] = { ...queue, autoPlay: queue.autoPlay ?? true, busy: false, evidence: null, error: null }
      } else {
        clearQueue(deviceId)
      }
      // Preserve existing session's volume/mute if restarting on same device
      const existing = sessions.value[deviceId]
      sessions.value = {
        ...sessions.value,
        [deviceId]: {
          ...createSession(deviceId, existing?.device_name ?? deviceId),
          status: 'playing', // Set playing immediately — don't wait for event
          volume: existing?.volume ?? 80,
          is_muted: existing?.is_muted ?? false,
          media: {
            media_type: queue?.items[queue.index]?.kind === 'file' ? 'file' : 'url',
            uri: mediaUri,
            title: mediaInfo?.title ?? mediaUri.split('/').pop() ?? mediaUri,
            mime_type: mediaInfo?.mime_type ?? '',
            file_size: null,
            duration: null,
            thumbnail: mediaInfo?.thumbnail ?? null,
          },
        },
      }
      startPolling()
      if (!switching) {
        openController(deviceId)
        void checkAutostartPrompt()
      }
      // Start progress simulation immediately — don't wait for cast_state_changed event
      // The device will start playing very soon after apiStartCast succeeds
      startSim(deviceId)

      return true
    } catch (err) {
      const session = sessions.value[deviceId]
      if (pending.get(deviceId) === request && session && !queues.value[deviceId]) updateSession(deviceId, { status: 'error' })
      console.error('Failed to start cast:', err)
      return false
    } finally {
      if (pending.get(deviceId) === request) pending.delete(deviceId)
    }
  }

  async function playEpisode(index: number, id = focusedDeviceId.value) {
    if (!id || pending.has(id)) return
    const queue = queues.value[id]
    const item = queue?.items[index]
    if (!queue || !item || queue.busy) return
    queue.busy = true
    queue.error = null
    queue.evidence = null
    try {
      if (queue.xsz) {
        const result = await apiSelectXszEpisode(index + 1)
        if (!result.selected) {
          queue.error = 'nextFailed'
          return
        }
        queue.index = index
        updateSession(id, { status: 'connecting' })
        return
      }
      const info = await resolveQueueItem(item)
      if (queues.value[id] !== queue || pending.has(id)) return
      const ok = await startCast(id, info.uri, info, {
        items: queue.items, index, autoPlay: queue.autoPlay,
      }, true)
      if (!ok && queues.value[id] === queue) queue.error = 'nextFailed'
    } catch (err) {
      if (queues.value[id] === queue) queue.error = 'nextFailed'
      console.error('Failed to switch episode:', err)
    } finally {
      queue.busy = false
    }
  }

  function nextEpisode(id = focusedDeviceId.value) {
    if (id && queues.value[id]) return playEpisode(queues.value[id].index + 1, id)
  }

  function previousEpisode() {
    if (focusedQueue.value) return playEpisode(focusedQueue.value.index - 1)
  }

  async function setQueueAutoPlay(enabled: boolean, id = focusedDeviceId.value) {
    if (!id) return
    const queue = queues.value[id]
    if (!queue) return
    queue.autoPlay = enabled
    if (queue.xsz) {
      try {
        await apiSetXszAutoPlay(enabled)
      } catch (err) {
        queue.error = 'nextFailed'
        console.error('Failed to set Xiaoshizi autoplay:', err)
      }
    }
  }

  /** Check if we should show the autostart prompt (first successful cast) */
  async function checkAutostartPrompt() {
    // Only prompt once per app lifetime
    const hasAsked = localStorage.getItem('has_asked_autostart')
    if (hasAsked) return

    try {
      const isEnabled = await getAutostart()
      if (!isEnabled) {
        // Delay 6s to let the controller modal appear first
        setTimeout(() => {
          showAutostartPrompt.value = true
        }, 6000)
      } else {
        // Already enabled, mark as asked to avoid future checks
        localStorage.setItem('has_asked_autostart', 'true')
      }
    } catch (err) {
      console.error('Failed to check autostart status:', err)
    }
  }

  async function stopCast(deviceId?: string) {
    if (deviceId) clearQueue(deviceId)
    else {
      pending.clear()
      queues.value = {}
    }
    stopping.value++
    try {
      await apiStopCast(deviceId)
    } catch (err) {
      // 远端设备可能已经离线：停止是本地必须完成的动作，
      // 不能因为桥接报错把会话永远留在界面上
      console.error('Failed to stop cast:', err)
    } finally {
      if (deviceId) {
        stopSim(deviceId)
        removeSession(deviceId)
      } else {
        // Stop all
        stopAllSim()
        sessions.value = {}
        focusedDeviceId.value = null
        showController.value = false
      }
      if (activeDeviceIds.value.length === 0) {
        stopPolling()
        showController.value = false
      }
      stopping.value--
    }
  }

  async function pauseCast(deviceId?: string) {
    const id = deviceId ?? focusedDeviceId.value
    if (!id) return
    if (queues.value[id]) queues.value[id].evidence = null
    try {
      await apiPauseCast(id)
      stopSim(id)
      updateSession(id, { status: 'paused' })
    } catch (err) {
      console.error('Failed to pause cast:', err)
    }
  }

  async function resumeCast(deviceId?: string) {
    const id = deviceId ?? focusedDeviceId.value
    if (!id) return
    try {
      await apiResumeCast(id)
      updateSession(id, { status: 'playing' })
      startSim(id)
    } catch (err) {
      console.error('Failed to resume cast:', err)
    }
  }

  async function seek(position: string, deviceId?: string) {
    const id = deviceId ?? focusedDeviceId.value
    if (!id) return
    if (queues.value[id]) queues.value[id].evidence = null
    try {
      await apiSeekCast(position, id)
      // Update position immediately for responsive UI
      const posSec = parseTimeToSeconds(position)
      updateSession(id, { position: posSec, positionTime: position })
      // Restart simulation from new position
      stopSim(id)
      const session = sessions.value[id]
      if (session?.status === 'playing') {
        startSim(id)
      }
    } catch (err) {
      console.error('Failed to seek:', err)
    }
  }

  async function setVolume(volume: number, deviceId?: string): Promise<number> {
    const id = deviceId ?? focusedDeviceId.value
    if (!id) return volume
    try {
      const result = await apiSetVolume(volume, id)
      updateSession(id, { volume: result })
      return result
    } catch (err) {
      console.error('Failed to set volume:', err)
      return sessions.value[id]?.volume ?? volume
    }
  }

  async function setMute(muted: boolean, deviceId?: string): Promise<void> {
    const id = deviceId ?? focusedDeviceId.value
    if (!id) return
    try {
      await apiSetMute(muted, id)
      updateSession(id, { is_muted: muted })
    } catch (err) {
      console.error('Failed to set mute:', err)
    }
  }

  // ── Event listeners ──
  async function setupListeners() {
    try {
      const { listen } = await import('@tauri-apps/api/event')

      unlistenFns.push(
        await listen<{ source?: string; device_id?: string; status: string; position?: string; duration?: string; volume?: number; is_muted?: boolean }>('cast_state_changed', (event) => {
          const { device_id, status, position, duration, source } = event.payload
          if (source === 'receiver') return
          const mappedStatus: Record<string, CastSession['status']> = {
            PLAYING: 'playing',
            PAUSED: 'paused',
            PAUSED_PLAYBACK: 'paused',
            STOPPED: 'stopped',
            NO_MEDIA_PRESENT: 'idle',
          }
          const newStatus = mappedStatus[status] ?? status as CastSession['status']

          // Determine which device this event is for
          // Fallback: single session in store → use it; otherwise use focused device
          const sessionIds = Object.keys(sessions.value)
          const targetId = device_id
            ?? (sessionIds.length === 1 ? sessionIds[0] : focusedDeviceId.value)
          if (!targetId) return

          const session = sessions.value[targetId]
          if (!session) return
          const queue = queues.value[targetId]
          if (queue?.busy || pending.has(targetId)) return
          if (queue) {
            if (!device_id) return
            if (advanceOnEnd(targetId, status)) return
            queue.evidence = newStatus === 'playing' && position && duration
              ? updatePlaybackEvidence(queue.evidence, status, position, duration, Date.now())
              : null
          }

          // Read current status BEFORE updating (guard depends on it)
          const prevStatus = sessions.value[targetId]?.status

          // Build updates
          const updates: Partial<CastSession> = { status: newStatus }
          if (position) {
            updates.position = parseTimeToSeconds(position)
            updates.positionTime = position
          }
          if (duration) {
            updates.durationTime = duration
          }
          if (event.payload.volume !== undefined) {
            updates.volume = event.payload.volume
          }
          if (event.payload.is_muted !== undefined) {
            updates.is_muted = event.payload.is_muted
          }

          updateSession(targetId, updates)

          // Start/stop progress simulation based on status
          if (newStatus === 'playing') {
            startSim(targetId)
          } else if (newStatus === 'paused' || newStatus === 'stopped' || newStatus === 'idle') {
            stopSim(targetId)
          }

          // Video finished or device stopped
          // Never remove sessions that are connecting, playing, or paused
          // (DLNA may send transient NO_MEDIA_PRESENT / STOPPED during playback)
          if (newStatus === 'stopped' || newStatus === 'idle') {
            // 保留队列，设备未报告完整进度时仍可手动选择下一集。
            if (queues.value[targetId]) return
            if (prevStatus === 'connecting' || prevStatus === 'playing' || prevStatus === 'paused') {
              return
            }
            const removeTargetId = targetId
            setTimeout(() => {
              const s = sessions.value[removeTargetId]
              if (s && !queues.value[removeTargetId] && (s.status === 'stopped' || s.status === 'idle')) {
                removeSession(removeTargetId)
              }
            }, 500)
            if (focusedDeviceId.value === targetId) {
              showController.value = false
            }
            if (activeDeviceIds.value.length === 0) {
              stopPolling()
            }
          }
        })
      )

      unlistenFns.push(
        await listen<{
          show: string
          current: number
          total: number
          items: Array<{ episode: number; title: string }>
          auto_play: boolean
          pending?: number | null
          error?: string
        }>('xsz_queue_changed', (event) => {
          const payload = event.payload
          const id = 'xsz-receiver'
          const items: QueueItem[] = payload.items.map(item => ({
            kind: 'bilibili',
            source: `xsz://${encodeURIComponent(payload.show)}/${item.episode}`,
            title: item.title,
          }))
          if (!payload.show || items.length === 0) return
          const current = Math.max(0, Math.min(items.length - 1, (payload.current || 1) - 1))
          const existing = sessions.value[id]
          queues.value[id] = {
            items,
            index: current,
            autoPlay: payload.auto_play,
            busy: Boolean(payload.pending),
            evidence: null,
            error: payload.error || null,
            xsz: { show: payload.show },
          }
          sessions.value = {
            ...sessions.value,
            [id]: {
              ...(existing ?? createSession(id, '小柿子')),
              status: payload.pending ? 'connecting' : (existing?.status === 'paused' ? 'paused' : 'playing'),
              device_name: '小柿子',
              media: {
                media_type: 'url',
                uri: existing?.media?.uri ?? '',
                title: items[current]?.title ?? payload.show,
                mime_type: 'video/*',
                file_size: null,
                duration: null,
                thumbnail: null,
              },
            },
          }
          focusedDeviceId.value = id
          showController.value = true
          void focusControllerWindow()
          startPolling()
        })
      )

      unlistenFns.push(
        await listen<{ device_id?: string; message: string }>('cast_error', (event) => {
          const targetId = event.payload.device_id ?? focusedDeviceId.value
          if (targetId && sessions.value[targetId]) {
            if (queues.value[targetId]) queues.value[targetId].evidence = null
            stopSim(targetId)
            updateSession(targetId, { status: 'error' })
          }
          console.error('Cast error:', event.payload.message)
        })
      )

      // 设备已离线：后端已结束该设备的投屏会话，前端同步清掉控制器
      unlistenFns.push(
        await listen<{ id: string }>('device_lost', (event) => {
          const id = event.payload.id
          if (!sessions.value[id]) return
          removeSession(id)
          if (activeDeviceIds.value.length === 0) {
            stopPolling()
            showController.value = false
          }
        })
      )
    } catch {
      // Running outside Tauri, skip listeners
    }
  }

  async function startMonitoring() {
    await Promise.all([fetchState(), setupListeners()])
    if (activeDeviceIds.value.length) startPolling()
  }

  function stopMonitoring() {
    stopPolling()
    stopAllSim()
    unlistenFns.splice(0).forEach(fn => fn())
  }

  return {
    // Multi-device state
    sessions,
    focusedDeviceId,
    focusedSession,
    focusedQueue,
    focusedQueueBusy,
    hasNextEpisode,
    hasQueue,
    startMonitoring,
    stopMonitoring,
    activeDeviceIds,
    loading,
    isStopping: computed(() => stopping.value > 0),
    showController,

    // Autostart prompt
    showAutostartPrompt,

    // Backward-compat (single-device view via focusedSession)
    castState,
    isIdle,
    isPlaying,
    isCasting,
    durationSeconds,
    positionSeconds,

    // Session helpers
    getSession,
    updateSession,

    // Controller
    openController,
    minimizeController,
    restoreController,

    // Local updates
    setLocalVolume,

    // Actions
    fetchState,
    startCast,
    nextEpisode,
    previousEpisode,
    playEpisode,
    setQueueAutoPlay,
    stopCast,
    pauseCast,
    resumeCast,
    seek,
    setVolume,
    setMute,

    // Autostart prompt actions
    closeAutostartPrompt: () => { showAutostartPrompt.value = false },
  }
})
