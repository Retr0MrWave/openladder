import { createRawSnippet, flushSync } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import { resetAppState, setNavigating, setUpdated } from '#lib/testing/app-state.svelte.ts';
import { announce, announcements } from '#lib/ui/announce.svelte.ts';
import { toast, toasts } from '#lib/ui/toast.svelte.ts';
import Layout from './+layout.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

const children = createRawSnippet(() => ({ render: () => '<h1>A page</h1>' }));
const show = () => render(Layout, { props: { data: {}, params: {}, children } });

afterEach(() => {
	resetAppState();
	toasts.clear();
	announcements.clear();
	document.getElementById('boot')?.remove();
});

describe('the root layout', () => {
	it('removes the boot indicator once the app has mounted', async () => {
		const boot = Object.assign(document.createElement('div'), { id: 'boot' });
		document.body.append(boot);
		await show();
		expect(document.getElementById('boot')).toBeNull();
		await expect.element(page.getByRole('heading', { name: 'A page' })).toBeVisible();
	});

	it('shows toasts and announcements, once each, for every page', async () => {
		await show();
		toast('Search stopped');
		announce('Match found.', 'assertive');
		flushSync();

		const notifications = page.getByRole('list', { name: 'Notifications' });
		await expect.element(notifications.getByText('Search stopped')).toBeVisible();
		expect(notifications.elements()).toHaveLength(1);
		await expect.element(page.getByRole('alert').getByText('Match found.')).toBeInTheDocument();
		expect(page.getByRole('alert').elements()).toHaveLength(1);
		expect(page.getByRole('status').elements()).toHaveLength(1);
	});

	it('offers to reload when a new version is out', async () => {
		await show();
		await expect.element(page.getByText(/new version/)).not.toBeInTheDocument();
		setUpdated(true);
		await expect
			.element(page.getByText('A new version of OpenLadder is available.'))
			.toBeVisible();
		await expect.element(page.getByRole('button', { name: 'Reload' })).toBeVisible();
	});

	it('shows progress while navigating, to the eye only', async () => {
		const screen = await show();
		const bar = () => screen.container.querySelector('[aria-hidden="true"].fixed');
		expect(bar()).toBeNull();
		setNavigating({ to: { url: new URL('http://localhost/play') } });
		flushSync();
		expect(bar()).not.toBeNull();
	});
});
