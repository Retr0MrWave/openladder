import { describe, expect, it } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import type { UserStatsOut } from '#lib/api/client.ts';
import { aGameStats, aStats } from '#lib/testing/fixtures.ts';
import StatTiles from './StatTiles.svelte';

const show = (stats: UserStatsOut) => render(StatTiles, { props: { stats } });

/** The tile labelled `label`: its term and its value. */
const tile = (label: string) =>
	page.elementLocator(page.getByRole('term').filter({ hasText: label }).element().parentElement!);

const chess = aGameStats({
	game: { id: 1, name: 'Chess' },
	rating: 2124,
	provisional: false,
	rank: 1,
	players_ranked: 12,
	matches_played: 40
});
const tennis = aGameStats({
	game: { id: 2, name: 'Tennis' },
	rating: 2148,
	provisional: true,
	rank: null,
	players_ranked: 30,
	matches_played: 6
});

describe('StatTiles', () => {
	it('shows four tiles from my stats', async () => {
		await show(aStats({ games: [chess, tennis] }));

		await expect.element(tile('Highest rating')).toHaveTextContent('2148');
		await expect.element(tile('Highest rating')).toHaveTextContent('in Tennis');
		await expect.element(tile('Best rank')).toHaveTextContent('in Chess · of 12');
		await expect.element(tile('Matches played')).toHaveTextContent('46');
		await expect.element(tile('Most played')).toHaveTextContent('Chess');
		await expect.element(tile('Most played')).toHaveTextContent('40 matches');
	});

	it("ranks me where I'm established, while the highest rating is provisional", async () => {
		await show(aStats({ games: [chess, tennis] }));

		// The server picks the highest by its cautious estimate, which may be provisional
		await expect.element(tile('Highest rating').getByText('Provisional')).toBeVisible();
		await expect.element(tile('Best rank')).toHaveTextContent('#1, gold');
		await expect.element(tile('Best rank')).toHaveTextContent('in Chess');
		await expect.element(tile('Best rank')).not.toHaveTextContent('Tennis');
	});

	it.each([
		[1, 'gold'],
		[2, 'silver'],
		[3, 'bronze']
	])('puts rank %d on a %s medal', async (rank, medal) => {
		await show(aStats({ games: [{ ...chess, rank }] }));
		await expect.element(tile('Best rank').getByText(`#${rank}`)).toHaveTextContent(medal);
	});

	it('shows a plain rank from 4 down', async () => {
		await show(aStats({ games: [{ ...chess, rank: 7 }] }));
		await expect.element(tile('Best rank').getByText('#7')).toHaveTextContent(/^#7$/);
	});

	it('says Provisional while I am not ranked anywhere', async () => {
		await show(aStats({ games: [tennis, { ...chess, rank: null, provisional: true }] }));
		await expect.element(tile('Best rank')).toHaveTextContent('Provisional');
		await expect.element(tile('Best rank')).toHaveTextContent('Not ranked yet');
	});

	it('shows a dash for what I have no data for yet', async () => {
		await show({
			matches_played: 0,
			games: [],
			highest_rated_game: null,
			most_played_game: null
		});
		await expect.element(tile('Highest rating')).toHaveTextContent('None yet');
		await expect.element(tile('Matches played')).toHaveTextContent('0');
		await expect.element(tile('Most played')).toHaveTextContent('None yet');
	});

	it('shows one match without a plural', async () => {
		await show(aStats({ games: [{ ...chess, matches_played: 1 }] }));
		await expect.element(tile('Most played')).toHaveTextContent(/1 match$/);
	});

	it('uses tabular figures for the numbers', async () => {
		await show(aStats({ games: [chess] }));
		const count = tile('Matches played').getByText('40');
		expect(getComputedStyle(count.element()).fontVariantNumeric).toBe('tabular-nums');
	});

	it('puts the tiles 2 × 2 on a phone, and in one row from md', async () => {
		await page.viewport(360, 640);
		await show(aStats({ games: [chess] }));
		const tops = () =>
			new Set(
				page
					.getByRole('term')
					.elements()
					.map((term) => Math.round(term.getBoundingClientRect().top))
			).size;
		expect(tops()).toBe(2);

		await page.viewport(1024, 768);
		await expect.poll(tops).toBe(1);
	});
});
