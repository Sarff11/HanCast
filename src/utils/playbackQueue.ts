export interface PlaybackEvidence {
  observedAt: number
  position: number
  duration: number
}

export interface QueueItem {
  kind: 'file' | 'bilibili'
  source: string
  title: string
}

export function fileQueue(paths: string[]): QueueItem[] {
  return sortMediaPaths(paths).map(source => ({
    kind: 'file', source, title: source.split(/[\\/]/).pop() || source,
  }))
}

const naturalOrder = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' })

export function sortMediaPaths(paths: string[]): string[] {
  return [...paths].sort((a, b) => naturalOrder.compare(a, b))
}

function seconds(value: string): number {
  if (!/^\d+:[0-5]\d:[0-5]\d(?:\.\d+)?$/.test(value)) return 0
  const parts = value.split(':').map(Number)
  const total = parts[0] * 3600 + parts[1] * 60 + parts[2]
  return Number.isFinite(total) ? total : 0
}

export function updatePlaybackEvidence(
  previous: PlaybackEvidence | null, status: string, position: string, duration: string, now: number,
): PlaybackEvidence | null {
  status = status.toUpperCase()
  if (status === 'IDLE' || status === 'STOPPED' || status === 'NO_MEDIA_PRESENT') return previous
  if (status === 'PAUSED' || status === 'PAUSED_PLAYBACK') return null
  if (status !== 'PLAYING') return previous
  const pos = seconds(position)
  const dur = seconds(duration)
  if (!pos || !dur || pos > dur) return null
  return { observedAt: now, position: pos, duration: dur }
}

export function hasPlaybackEnded(evidence: PlaybackEvidence | null, status: string, now: number): boolean {
  if (!evidence || !['STOPPED', 'NO_MEDIA_PRESENT', 'IDLE'].includes(status.toUpperCase())) return false
  if (now < evidence.observedAt || now - evidence.observedAt > 10000) return false
  // 设备通常只上报整数秒，短片的最后一次采样可能停在结束前一秒。
  const tolerance = Math.min(3, Math.max(1, evidence.duration * 0.05))
  return evidence.duration - evidence.position <= tolerance
}
