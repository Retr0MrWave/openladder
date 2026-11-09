import { describe, expect, it, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import { setUpdated } from '#lib/testing/app-state.svelte.ts';
import { announcements } from '#lib/ui/announce.svelte.ts';
import OfflineBanner from './OfflineBanner.svelte';
import UpdateBar from './UpdateBar.svelte';

vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

describe('OfflineBanner', () => {
	it('says when the browser is offline, and when it is back', async () => {
		announcements.clear();
		const screen = await render(OfflineBanner, { offline: true });
		await expect
			.element(page.getByText("You're offline. We'll reconnect automatically."))
			.toBeVisible();
		expect(announcements.polite.map(({ text }) => text)).toEqual([
			"You're offline. We'll reconnect automatically."
		]);

		await screen.rerender({ offline: false });
		await expect.element(page.getByText(/You're offline/)).not.toBeInTheDocument();
		expect(announcements.polite.at(-1)?.text).toBe("You're back online.");
	});

	it('says nothing while online', async () => {
		announcements.clear();
		await render(OfflineBanner, { offline: false });
		await expect.element(page.getByText(/offline/)).not.toBeInTheDocument();
		expect(announcements.polite).toEqual([]);
	});
});

describe('UpdateBar', () => {
	it('reloads the page for a new version', async () => {
		const reload = vi.fn();
		setUpdated(true);
		await render(UpdateBar, { reload });
		await page.getByRole('button', { name: 'Reload' }).click();
		expect(reload).toHaveBeenCalledOnce();
		setUpdated(false);
	});
});
