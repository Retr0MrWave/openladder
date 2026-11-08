import { flushSync } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import { announcements } from './announce.svelte.ts';
import { toast, TOAST_MS, toasts } from './toast.svelte.ts';
import Toaster from './Toaster.svelte';

const dismiss = () => page.getByRole('button', { name: 'Dismiss' });

describe('Toaster', () => {
	beforeEach(() => announcements.clear());
	afterEach(() => toasts.clear());

	it('is hidden with nothing to show', async () => {
		await render(Toaster);
		await expect
			.element(page.getByRole('list', { name: 'Notifications' }))
			.not.toBeInTheDocument();
	});

	it('shows a toast with a dismiss button', async () => {
		await render(Toaster);
		toast('Search stopped');
		await expect.element(page.getByRole('listitem')).toHaveTextContent('Search stopped');
		await dismiss().click();
		await expect.element(page.getByText('Search stopped')).not.toBeInTheDocument();
	});

	it('runs an action, then dismisses', async () => {
		const onclick = vi.fn();
		await render(Toaster);
		toast('Search stopped', { action: { label: 'Undo', onclick } });
		await page.getByRole('button', { name: 'Undo' }).click();
		expect(onclick).toHaveBeenCalledOnce();
		await expect.element(page.getByText('Search stopped')).not.toBeInTheDocument();
	});

	it('holds no live region of its own: announce() is the only one', async () => {
		await render(Toaster);
		toast('Search stopped');
		await expect.element(page.getByRole('listitem')).toBeVisible();
		expect(page.getByRole('list').element().closest('[aria-live]')).toBeNull();
		expect(page.getByRole('list').element().querySelector('[aria-live], [role]')).toBeNull();
	});

	it('moves focus to the next toast when a focused one is dismissed', async () => {
		await render(Toaster);
		toast('First');
		toast('Second');
		await expect.element(page.getByText('Second')).toBeVisible();

		const first = page.getByRole('listitem').first().getByRole('button');
		await first.click();
		await expect
			.element(page.getByRole('listitem').getByRole('button', { name: 'Dismiss' }))
			.toHaveFocus();
	});

	describe('countdown', () => {
		afterEach(() => void vi.useRealTimers());

		/** Mounts first: rendering needs real timers. */
		async function mount() {
			await render(Toaster);
			vi.useFakeTimers();
		}

		const tickFor = (ms: number) => {
			vi.advanceTimersByTime(ms);
			flushSync();
		};

		it('pauses while the pointer is on a toast', async () => {
			await mount();
			toast('Search stopped');
			flushSync();
			const list = page.getByRole('list').element();

			list.dispatchEvent(new PointerEvent('pointerenter'));
			flushSync();
			tickFor(TOAST_MS * 2);
			expect(toasts.items).toHaveLength(1);

			list.dispatchEvent(new PointerEvent('pointerleave'));
			flushSync();
			tickFor(TOAST_MS);
			expect(toasts.items).toHaveLength(0);
		});

		it('pauses while focus is on a toast', async () => {
			await mount();
			toast('Search stopped');
			flushSync();

			(dismiss().element() as HTMLElement).focus();
			flushSync();
			tickFor(TOAST_MS * 2);
			expect(toasts.items).toHaveLength(1);

			(dismiss().element() as HTMLElement).blur();
			flushSync();
			tickFor(TOAST_MS);
			expect(toasts.items).toHaveLength(0);
		});

		it('does not stay paused when the toast under the pointer goes away', async () => {
			await mount();
			toast('First');
			flushSync();
			page.getByRole('list').element().dispatchEvent(new PointerEvent('pointerenter'));
			flushSync();

			toasts.clear();
			flushSync();
			toast('Second');
			flushSync();

			tickFor(TOAST_MS);
			expect(toasts.items).toHaveLength(0);
		});

		it('does not stay paused when a toast with focus is pushed out', async () => {
			await mount();
			toast('First');
			flushSync();
			(dismiss().element() as HTMLElement).focus();
			flushSync();

			toast('Second');
			toast('Third');
			toast('Fourth');
			flushSync();

			tickFor(TOAST_MS);
			expect(toasts.items).toHaveLength(0);
		});
	});

	it('sits above the fixed bars', async () => {
		document.documentElement.style.setProperty('--ol-fixed-bottom', '100px');
		await page.viewport(360, 640);
		await render(Toaster);
		toast('Search stopped');
		await expect.element(page.getByRole('listitem')).toBeVisible();
		const box = page.getByRole('listitem').element().getBoundingClientRect();
		expect(box.bottom).toBeLessThanOrEqual(640 - 100);
		expect(box.right).toBeLessThanOrEqual(360);
		document.documentElement.style.removeProperty('--ol-fixed-bottom');
	});

	it('is reachable from the keyboard', async () => {
		await render(Toaster);
		toast('Search stopped');
		await expect.element(dismiss()).toBeVisible();
		await userEvent.tab();
		await expect.element(dismiss()).toHaveFocus();
	});
});
