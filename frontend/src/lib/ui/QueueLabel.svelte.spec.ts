import { describe, expect, it } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import { aQueueRef } from '#lib/testing/fixtures.ts';
import QueueLabel, { queueLabel } from './QueueLabel.svelte';

const doubles = aQueueRef({ name: 'Doubles', game: { id: 2, name: 'Table tennis' } });

describe('QueueLabel', () => {
	it('names the game, then the queue', async () => {
		await render(QueueLabel, { queue: doubles });
		await expect.element(page.getByText('Table tennis · Doubles')).toBeVisible();
	});

	it('has the same words as plain text, for announcements', () => {
		expect(queueLabel(doubles)).toBe('Table tennis · Doubles');
	});

	it('shows names as text, never as markup', async () => {
		const queue = aQueueRef({ name: '<b>Bold</b>' });
		const screen = await render(QueueLabel, { queue });
		await expect.element(page.getByText('Tennis · <b>Bold</b>')).toBeVisible();
		expect(screen.container.querySelector('b')).toBeNull();
	});
});
