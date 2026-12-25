import { afterEach } from 'vitest';
import { cleanup } from '@testing-library/svelte';

// jsdom 没有实现 matchMedia，组件（如 PageRail 的断点判断）在测试环境里用最小桩代替。
if (typeof window !== 'undefined' && typeof window.matchMedia !== 'function') {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }),
  });
}

// jsdom 没有实现 PointerEvent（带 pointerType），测试里用最小桩模拟鼠标 / 触屏输入。
if (typeof window !== 'undefined' && typeof window.PointerEvent !== 'function') {
  class PointerEventPolyfill extends MouseEvent {
    pointerType: string;
    constructor(type: string, init: PointerEventInit = {}) {
      super(type, init);
      this.pointerType = init.pointerType ?? '';
    }
  }
  Object.defineProperty(window, 'PointerEvent', { writable: true, value: PointerEventPolyfill });
  Object.defineProperty(globalThis, 'PointerEvent', { writable: true, value: PointerEventPolyfill });
}

afterEach(() => {
  cleanup();
});