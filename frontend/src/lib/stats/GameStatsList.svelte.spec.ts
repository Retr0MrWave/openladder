import { describe, expect, it } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import type { GameOut, UserGameStatsOut } from '#lib/api/client.ts';
import { aGame, aGameStats } from '#lib/testing/fixtures.ts';
import GameStatsList from './GameStatsList.svelte';

const show = (games: GameOut[], stats: UserGameStatsOut[]) =>
	render(GameStatsList, { props: { games, stats } });

const tennis = aGame({ id: 1, name: 'Tennis' });
const chess = aGame({ id: 2, name: 'Chess' });
const darts = aGame({ id: 3, name: 'Darts' });

const tennisStats = aGameStats({
	game: { id: 1, name: 'Tennis' },
	rating: 1532,
	provisional: false,
	rank: 3,
	players_ranked: 12,
	matches_played: 14
});
const dartsStats = aGameStats({
	game: { id: 3, name: 'Darts' },
	rating: 1490,
	provisional: true,
	rank: null,
	players_ranked: 4,
	matches_played: 1
});

describe('GameStatsList', () => {
	it('lists every game, linking to its stats', async () => {
		await show([tennis, chess, darts], [tennisStats, dartsStats]);

		const items = page.getByRole('listitem');
		expect(items.elements()).toHaveLength(3);
		await expect
			.element(page.getByRole('link', { name: /Tennis/ }))
			.toHaveAttribute('href', '/stats/1');
		await expect
			.element(page.getByRole('link', { name: /Chess/ }))
			.toHaveAttribute('href', '/stats/2');
		await expect
			.element(page.getByRole('link', { name: /Darts/ }))
			.toHaveAttribute('href', '/stats/3');
	});

	it('shows my rating, rank and matches in a game', async () => {
		await show([tennis], [tennisStats]);
		const card = page.getByRole('link', { name: /Tennis/ });
		await expect.element(card).toHaveTextContent('1532');
		await expect.element(card).toHaveTextContent('#3 of 12 · 14 matches');
		await expect.element(card.getByText('Provisional')).not.toBeInTheDocument();
	});

	it("marks a provisional rating, which isn't ranked yet", async () => {
		await show([darts], [dartsStats]);
		const card = page.getByRole('link', { name: /Darts/ });
		await expect.element(card).toHaveTextContent('1490');
		await expect.element(card.getByText('Provisional')).toBeVisible();
		await expect.element(card).toHaveTextContent('Not ranked yet · 1 match');
	});

	it("says when I haven't played a game", async () => {
		await show([tennis, chess], [tennisStats]);
		const card = page.getByRole('link', { name: /Chess/ });
		await expect.element(card).toHaveTextContent('Not played yet');
		await expect.element(card).not.toHaveTextContent('rating');
	});

	it('still lists a game I have stats in that the game list missed', async () => {
		await show([tennis], [tennisStats, dartsStats]);
		await expect
			.element(page.getByRole('link', { name: /Darts/ }))
			.toHaveAttribute('href', '/stats/3');
		expect(page.getByRole('listitem').elements()).toHaveLength(2);
	});
});
