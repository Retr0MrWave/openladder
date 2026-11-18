import { page } from 'vitest/browser';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import SiteFooter from './SiteFooter.svelte';

describe('SiteFooter', () => {
	afterEach(() => void vi.unstubAllEnvs());

	it('shows the copyright and links to the source code on GitHub', async () => {
		render(SiteFooter);

		const year = new Date().getFullYear();
		await expect
			.element(page.getByRole('contentinfo'))
			.toHaveTextContent(`© 2023–${year} OpenLadder contributors`);
		const link = page.getByRole('link', { name: 'Source code on GitHub', exact: true });
		await expect
			.element(link)
			.toHaveAttribute('href', 'https://github.com/Retr0MrWave/openladder');
		await expect.element(link).toHaveAttribute('rel', 'external');
	});

	it("doesn't claim GitHub for a fork's source elsewhere", async () => {
		vi.stubEnv('VITE_SOURCE_URL', 'https://gitlab.com/someone/openladder');
		render(SiteFooter);

		const link = page.getByRole('link', { name: 'Source code', exact: true });
		await expect.element(link).toHaveAttribute('href', 'https://gitlab.com/someone/openladder');
	});

	it('keeps the link a comfortable target', async () => {
		render(SiteFooter);

		const box = page.getByRole('link').element().getBoundingClientRect();
		expect(box.width).toBeGreaterThanOrEqual(44);
		expect(box.height).toBeGreaterThanOrEqual(44);
	});
});
