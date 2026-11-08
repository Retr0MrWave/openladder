/**
 * Stand-ins for every export of `$app/navigation`, for specs that render code using it:
 *
 *     vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
 *
 * A missing export makes the whole spec file fail to import, so `app-navigation.svelte.spec.ts`
 * compares this list with the real one. The mocks keep their calls between tests: clear them with
 * `vi.clearAllMocks()`.
 */
import { vi } from 'vitest';

export const afterNavigate = vi.fn();
export const beforeNavigate = vi.fn();
export const onNavigate = vi.fn();
export const disableScrollHandling = vi.fn();
export const goto = vi.fn(async () => {});
export const invalidate = vi.fn(async () => {});
export const invalidateAll = vi.fn(async () => {});
export const refreshAll = vi.fn(async () => {});
export const preloadCode = vi.fn(async () => {});
export const preloadData = vi.fn(async () => ({ type: 'loaded', status: 200, data: {} }));
export const pushState = vi.fn();
export const replaceState = vi.fn();
export const snapshot = vi.fn();
