import { describe, expect, it } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import type { GameOut, MatchmakingStatusOut } from '#lib/api/client.ts';
import { QueueStore } from '#lib/stores/queue.svelte.ts';
import { aGame, aQueue, aQueueRef, aStatus, aTicket } from '#lib/testing/fixtures.ts';
import GameCard from './GameCard.svelte';

const tennis = aGame({
	id: 1,
	name: 'Tennis',
	queues: [aQueue({ id: 1, name: 'Singles' }), aQueue({ id: 2, name: 'Doubles' })]
});
const chess = aQueueRef({ id: 9, name: 'Blitz', game: { id: 4, name: 'Chess' } });

/** The card for `game`, with the queue store answering `status` (unknown by default). */
function show(game: GameOut, status: MatchmakingStatusOut | null = null) {
	const store = new QueueStore();
	store.status = status;
	return render(GameCard, { game, store });
}

describe('a game card', () => {
	it('links to the game, with my rating and its queues', async () => {
		await show({ ...tennis, my_rating: 1532, my_rating_provisional: false });

		const link = page.getByRole('link', { name: /Tennis/ });
		await expect.element(link).toHaveAttribute('href', '/play/1');
		await expect.element(link).toHaveTextContent('Your rating');
		await expect.element(link).toHaveTextContent('1532');
		await expect.element(link).toHaveTextContent('Singles · Doubles');
		await expect.element(link).not.toHaveTextContent('Provisional');
	});

	it('marks a provisional rating', async () => {
		await show({ ...tennis, my_rating: 1500, my_rating_provisional: true });
		await expect.element(page.getByRole('link')).toHaveTextContent('Provisional');
	});

	it("says when I haven't got a rating yet", async () => {
		await show(tennis);
		await expect.element(page.getByRole('link')).toHaveTextContent('No rating yet');
		await expect.element(page.getByRole('link')).not.toHaveTextContent('Your rating');
	});

	it("isn't a link without queues, and says why", async () => {
		await show(aGame({ name: 'Chess', queues: [] }));
		await expect.element(page.getByText('Chess')).toBeVisible();
		await expect.element(page.getByText('No queues yet')).toBeVisible();
		await expect.element(page.getByRole('link')).not.toBeInTheDocument();
	});

	it.each([
		['a search', aStatus('searching'), 'Searching'],
		['a paused search', aStatus('paused'), 'Search paused']
	])('shows %s in one of its queues', async (_what, status, badge) => {
		await show(tennis, status); // the ticket is for Tennis · Singles
		await expect.element(page.getByRole('link')).toHaveTextContent(badge);
	});

	it.each([
		['not searching', aStatus('not_searching')],
		['searching in another game', aStatus('searching', { ticket: aTicket({ queue: chess }) })],
		['not known yet', null]
	])('shows no search when %s', async (_what, status) => {
		await show(tennis, status);
		await expect.element(page.getByRole('link')).toBeVisible();
		await expect.element(page.getByRole('link')).not.toHaveTextContent('Search');
	});
});
