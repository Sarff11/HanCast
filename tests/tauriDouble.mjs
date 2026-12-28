// 桌面 IPC 的测试边界，事件和命令都经过实际 Pinia store。
export const listeners = new Map()
export async function listen(name, callback) {
  listeners.set(name, callback)
  return () => listeners.delete(name)
}
export function invoke(command, args) {
  return globalThis.window.handleCommand(command, args)
}
