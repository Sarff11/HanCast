import test from 'node:test'
import assert from 'node:assert/strict'
import { sortMediaPaths, updatePlaybackEvidence, hasPlaybackEnded } from '../src/utils/playbackQueue.ts'

test('episodes are ordered numerically', () => {
  assert.deepEqual(sortMediaPaths(['第10集.mp4', '第2集.mp4', '第1集.mp4']), ['第1集.mp4', '第2集.mp4', '第10集.mp4'])
})

test('only a recently observed near-end playback can advance the queue', () => {
  const evidence = updatePlaybackEvidence(null, 'PLAYING', '00:09:58', '00:10:00', 1000)
  assert.equal(hasPlaybackEnded(evidence, 'STOPPED', 2000), true)
  assert.equal(hasPlaybackEnded(evidence, 'STOPPED', 20000), false)
  assert.equal(hasPlaybackEnded(evidence, 'PLAYING', 2000), false)
  assert.equal(hasPlaybackEnded(null, 'STOPPED', 2000), false)
})

test('early stops, pauses and stale progress do not start the next episode', () => {
  const early = updatePlaybackEvidence(null, 'PLAYING', '00:02:00', '00:10:00', 1000)
  assert.equal(hasPlaybackEnded(early, 'STOPPED', 2000), false)
  const near = updatePlaybackEvidence(null, 'PLAYING', '00:09:58', '00:10:00', 1000)
  assert.equal(updatePlaybackEvidence(near, 'PAUSED', '00:09:58', '00:10:00', 2000), null)
  assert.equal(hasPlaybackEnded(null, 'STOPPED', 3000), false)
})

test('the sidecar playing and idle states can advance a completed item', () => {
  const evidence = updatePlaybackEvidence(null, 'playing', '00:09:59', '00:10:00', 1000)
  assert.equal(hasPlaybackEnded(evidence, 'idle', 2000), true)
  assert.equal(hasPlaybackEnded(evidence, 'stopped', 2000), true)
  assert.equal(updatePlaybackEvidence(evidence, 'paused', '00:09:59', '00:10:00', 2000), null)
})

test('短片最后一秒后停止可以连播，异常时间和提前停止不触发', () => {
  const sample = pos => updatePlaybackEvidence(null, 'playing', pos, '0:00:10', 1000)
  assert.equal(hasPlaybackEnded(sample('0:00:09'), 'idle', 2000), true)
  assert.equal(hasPlaybackEnded(sample('0:00:08'), 'idle', 2000), false)
  assert.equal(sample('0::09'), null)
  assert.equal(updatePlaybackEvidence(null, 'playing', '0:00:60', '0:01:00', 1000), null)
})
