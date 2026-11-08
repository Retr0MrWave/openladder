import { describe, expect, it } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../layout.css';
import Page from './+page.svelte';
import { load } from './+page.ts';

describe('/dev/ui', () => {
	it('loads on the dev server', async () => {
		expect(await load({} as Parameters<typeof load>[0])).toBeUndefined();
	});

	it('shows every part of the kit, each control with a name', async () => {
		await render(Page, { props: { data: {}, params: {} } as never });
		await expect.element(page.getByRole('heading', { level: 1, name: 'UI kit' })).toBeVisible();
		for (const name of ['Colours', 'Type', 'Buttons', 'Forms', 'Display', 'Overlays']) {
			await expect.element(page.getByRole('heading', { level: 2, name })).toBeVisible();
		}
		const controls = document.querySelectorAll<HTMLElement>('button, a[href], input, select');
		expect(controls.length).toBeGreaterThan(20);
		for (const control of controls) {
			const labelled = 'labels' in control && (control.labels as NodeList).length > 0;
			const named =
				labelled || control.getAttribute('aria-label') || control.textContent?.trim();
			expect(named, control.outerHTML).toBeTruthy();
		}
	});
});
