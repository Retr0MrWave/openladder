import { afterEach, describe, expect, it } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import { announce, announcements } from './announce.svelte.ts';
import Announcer from './Announcer.svelte';

describe('Announcer', () => {
	afterEach(() => announcements.clear());

	const polite = () => page.getByRole('status');
	const assertive = () => page.getByRole('alert');

	it('has both live regions before the first message', async () => {
		await render(Announcer);
		await expect.element(polite()).toHaveAttribute('aria-live', 'polite');
		await expect.element(assertive()).toHaveAttribute('aria-live', 'assertive');
		expect(polite().element().textContent).toBe('');
		expect(assertive().element().textContent).toBe('');
	});

	it('puts a message in the region for its politeness, polite by default', async () => {
		await render(Announcer);
		announce('Search paused');
		announce('Match found', 'assertive');
		await expect.element(polite()).toHaveTextContent('Search paused');
		await expect.element(assertive()).toHaveTextContent('Match found');
		await expect.element(polite()).not.toHaveTextContent('Match found');
	});

	it('reads a repeated message again, as a new element', async () => {
		await render(Announcer);
		announce('Search paused');
		await expect.element(polite()).toHaveTextContent('Search paused');
		const first = polite().element().querySelector('p');

		announce('Search paused');
		await expect.poll(() => polite().element().querySelectorAll('p').length).toBe(2);
		expect(polite().element().querySelector('p:last-child')).not.toBe(first);
	});

	it('keeps several messages from one tick', async () => {
		await render(Announcer);
		announce('One');
		announce('Two');
		await expect.element(polite()).toHaveTextContent('OneTwo');
	});

	it('drops old messages', async () => {
		await render(Announcer);
		for (const text of ['One', 'Two', 'Three', 'Four']) announce(text);
		await expect.element(polite()).toHaveTextContent('TwoThreeFour');
	});
});
