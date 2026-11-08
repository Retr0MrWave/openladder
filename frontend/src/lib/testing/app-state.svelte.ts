/**
 * Settable stand-ins for `$app/state`, for specs that render code using it:
 *
 *     vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));
 *
 * Specs that change this state call `resetAppState()` in `afterEach`.
 */
import type { Page } from '$app/state';
import { vi } from 'vitest';

const initialPage = (): Page => ({
	url: new URL('http://localhost/'),
	params: {},
	route: { id: null },
	status: 200,
	error: null,
	data: {},
	state: {},
	shallow: null,
	form: null
});

const idleNavigation = () => ({
	from: null,
	to: null,
	type: null,
	willUnload: null,
	delta: null,
	complete: null
});

export const page = $state<Page>(initialPage());
export const navigating = $state<Record<string, unknown>>(idleNavigation());
export const updated = $state({ current: false, check: vi.fn(async () => false) });

export const setPage = (next: Partial<Page>) => void Object.assign(page, next);
export const setNavigating = (next: Record<string, unknown>) =>
	void Object.assign(navigating, next);
export const setUpdated = (current: boolean) => void (updated.current = current);

export function resetAppState() {
	setPage(initialPage());
	setNavigating(idleNavigation());
	setUpdated(false);
}
