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

afterEach(() => {
  cleanup();
});