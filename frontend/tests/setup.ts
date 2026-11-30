// Node.js 24+ exposes a built-in `localStorage` global that stays undefined
// unless the process runs with `--localstorage-file`. It shadows the jsdom
// storage that Vitest would otherwise install, so tests that persist the theme
// crash on `localStorage.clear()`. Provide the standard Storage API instead.
class MemoryStorage implements Storage {
  private readonly items = new Map<string, string>()

  get length() { return this.items.size }

  clear() { this.items.clear() }

  getItem(key: string) { return this.items.get(key) ?? null }

  key(index: number) { return [...this.items.keys()][index] ?? null }

  removeItem(key: string) { this.items.delete(key) }

  setItem(key: string, value: string) { this.items.set(key, String(value)) }
}

if (typeof globalThis.localStorage === 'undefined') {
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    enumerable: false,
    writable: true,
    value: new MemoryStorage(),
  })
}
