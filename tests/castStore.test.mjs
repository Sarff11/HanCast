import { after, beforeEach, afterEach, test } from 'node:test'
import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { createServer } from 'vite'
import { createPinia } from 'pinia'

const stub = resolve('tests/tauriDouble.mjs')
const vite = await createServer({
  server: { middlewareMode: true, hmr: false, watch: null },
  resolve: { alias: { '@tauri-apps/api/core': stub, '@tauri-apps/api/event': stub } },
})
after(() => vite.close())
const { useMediaStore } = await vite.ssrLoadModule('/src/stores/media.ts')
const { useCastStore } = await vite.ssrLoadModule('/src/stores/cast.ts')
const { listeners } = await vite.ssrLoadModule('/tests/tauriDouble.mjs')
let cast, media, started, onParse, onPlay, onResolve
const tick = () => new Promise(resolve => setImmediate(resolve))
beforeEach(async () => {
  started = []
  onParse = file => ({ media_type: 'file', uri: file, title: file, mime_type: 'video/mp4' })
  onPlay = () => {}
  onResolve = () => { throw new Error('未指定分 P') }
  globalThis.window = {
    __TAURI_INTERNALS__: { metadata: {} },
    handleCommand(cmd, args) {
      if (cmd === 'resolve_bilibili') return onResolve(args.url)
      if (cmd === 'parse_media_file') return onParse(args.filePath)
      if (cmd === 'start_cast') {
        started.push([args.deviceId, args.mediaUri])
        return onPlay()
      }
      if (cmd === 'get_cast_state') return { status: 'idle' }
      if (cmd === 'get_autostart') return true
    },
  }
  Object.defineProperty(globalThis, 'localStorage', {value: { getItem: () => 'true' }, configurable: true})
  const pinia = createPinia()
  cast = useCastStore(pinia)
  media = useMediaStore(pinia)
  await cast.startMonitoring()
  await media.parseFiles(['10.mp4', '1.mp4', '2.mp4'])
})
afterEach(async () => {
  await cast.stopCast()
  cast.stopMonitoring()
  delete globalThis.window
  delete globalThis.localStorage
})

function start(id) {
  return cast.startCast(id, media.mediaInfo.uri, media.mediaInfo, {items: media.queueItems, index: 0})
}
function report(status, position, extra = {}) {
  const payload = { status, position, duration: '00:10:00', device_id: 'A', source: 'sender', ...extra }
  listeners.get('cast_state_changed')({ payload })
}

test('投屏中选集失败仍能从原剧集重试', async () => {
  onParse = () => { throw new Error('无法读取') }
  await media.selectEpisode(1)
  assert.equal(media.queueIndex, 0)
  assert.equal(media.mediaInfo.uri, '1.mp4')
  assert.equal(media.isReady, true)
  assert.match(media.error, /无法读取/)
})

test('手动切集后不抢另一台设备的焦点，也不会弹出已收起的控制器', async () => {
  await start('A')
  await start('B')
  cast.minimizeController()
  await cast.nextEpisode('A')
  assert.equal(cast.focusedDeviceId, 'B')
  assert.equal(cast.showController, false)
  assert.equal(cast.sessions.A.media.title, '2.mp4')
  assert.equal(cast.sessions.B.media.title, '1.mp4')
})

test('停止后丢弃迟到的切集成功响应', async () => {
  await start('A')
  let finish
  onPlay = () => new Promise(r => { finish = r })
  const switchResult = cast.nextEpisode()
  await tick()
  await cast.stopCast('A')
  finish()
  await switchResult
  assert.equal(cast.sessions.A, undefined)
  assert.equal(cast.showController, false)
})

test('临近结尾的接收端事件不触发发送队列，两次结束只切一集', async () => {
  await start('A')
  report('playing', '00:09:59')
  report('idle', '00:00:00', {source: 'receiver'})
  await tick()
  assert.equal(started.length, 1)
  report('idle', '00:00:00')
  report('idle', '00:00:00')
  await tick()
  assert.deepEqual(started, [['A', '1.mp4'], ['A', '2.mp4']])
  assert.equal(cast.focusedQueue.index, 1)
  await cast.previousEpisode()
  assert.equal(cast.focusedQueue.index, 0)
})

test('关闭自动续播仍然可以手动下一集，最后一集不会循环', async () => {
  await start('A')
  cast.focusedQueue.autoPlay = false
  report('playing', '00:09:58')
  report('idle', '00:00:00')
  await tick()
  assert.equal(started.length, 1)
  await cast.nextEpisode()
  assert.equal(cast.focusedQueue.autoPlay, false)
  await cast.nextEpisode()
  await cast.nextEpisode()
  assert.equal(cast.hasNextEpisode, false)
  assert.equal(started.length, 3)
})

test('切集解析中停止不会发出第二次投屏', async () => {
  await start('A')
  let finish
  onParse = () => new Promise(r => { finish = r })
  const pending = cast.nextEpisode()
  await tick()
  await cast.stopCast('A')
  finish({uri: '2.mp4'})
  await pending
  assert.equal(started.length, 1)
})

test('自动切集取流失败时不循环请求，手动重试可恢复', async () => {
  await start('A')
  const parse = onParse
  let attempts = 0
  onParse = () => { attempts++; throw new Error('暂时无法读取') }
  report('playing', '00:09:59')
  report('idle', '00:00:00')
  await tick()
  report('idle', '00:00:00')
  assert.equal(attempts, 1)
  assert.equal(cast.focusedQueue.error, 'nextFailed')
  assert.equal(cast.focusedQueue.busy, false)
  assert.equal(cast.focusedQueue.index, 0)
  onParse = parse
  await cast.nextEpisode()
  assert.equal(cast.focusedQueue.error, null)
  assert.equal(cast.focusedQueue.index, 1)
})


test('播放错误后的停止状态不能当作片尾，保留手动切集', async () => {
  await start('A')
  report('playing', '00:09:59')
  listeners.get('cast_error')({payload: {device_id: 'A', message: '播放失败'}})
  report('idle', '00:00:00')
  await tick()
  assert.equal(started.length, 1)
  await cast.nextEpisode()
  assert.equal(cast.focusedQueue.index, 1)
})

test('一台设备正在切集时，另一台设备的控制器仍可用', async () => {
  await start('A')
  await start('B')
  let finish
  onPlay = () => new Promise(r => { finish = r })
  const pending = cast.nextEpisode('A')
  await tick()
  assert.equal(cast.focusedQueueBusy, false)
  cast.restoreController('A')
  assert.equal(cast.focusedQueueBusy, true)
  assert.equal(cast.isStopping, false)
  finish()
  await pending
  assert.equal(cast.focusedQueueBusy, false)
})


test('从 B 站第 2 P 开播，只在切集时解析第 3 P，末集不回到开头', async () => {
  const episodes = [1, 2, 3].map(p => ({title: 'P' + p, url: 'https://www.bilibili.com/video/BV1234567890?p=' + p}))
  const resolved = []
  onResolve = url => {
    resolved.push(url)
    const index = episodes.findIndex(e => e.url === url)
    return {uri: 'proxy' + index, title: episodes[index].title, episodes, episode_index: index}
  }
  await media.parseUrl(episodes[1].url)
  assert.equal(media.queueIndex, 1)
  await cast.startCast('A', media.mediaInfo.uri, media.mediaInfo, media.preparedQueue)
  media.reset()
  assert.deepEqual(resolved, [episodes[1].url])
  report('playing', '00:09:59')
  report('idle', '00:00:00')
  await tick()
  assert.deepEqual(resolved, [episodes[1].url, episodes[2].url])
  assert.equal(cast.focusedQueue.index, 2)
  assert.equal(cast.focusedSession.media.title, 'P3')
  report('playing', '00:09:59')
  report('idle', '00:00:00')
  await tick()
  assert.deepEqual(started, [['A', 'proxy1'], ['A', 'proxy2']])
})

test('暂停或回拖后不能用旧的片尾进度续播', async () => {
  await start('A')
  report('playing', '00:09:59')
  await cast.pauseCast('A')
  report('idle', '00:00:00')
  await tick()
  assert.equal(started.length, 1)
  report('playing', '00:09:59')
  await cast.seek('00:02:00', 'A')
  report('idle', '00:00:00')
  await tick()
  assert.equal(started.length, 1)
})
