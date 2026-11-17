import { describe, expect, it, onTestFinished } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import type { LeaderboardPageOut } from '#lib/api/client.ts';
import {
	aLeaderboardEntry,
	aLeaderboardPage,
	alice,
	aUser,
	bob,
	carol,
	dave
} from '#lib/testing/fixtures.ts';
import Leaderboard from './Leaderboard.svelte';

const tennis = { id: 7, name: 'Tennis' };

const show = (leaderboard: LeaderboardPageOut, userId = alice.id) =>
	render(Leaderboard, { props: { leaderboard, game: tennis, userId } });

const table = () => page.getByRole('table', { name: 'Leaderboard for Tennis' });
/** The table's body rows, without the header. */
const rows = () => table().getByRole('row').elements().slice(1);
/** A row's cells, as text, separated by ` | `. */
const text = (row: Element) =>
	[...row.querySelectorAll('th, td')]
		.map((cell) => cell.textContent?.replace(/\s+/g, ' ').trim())
		.join(' | ');

const erin = aUser({ id: 5, username: 'erin' });

const entries = [
	aLeaderboardEntry({ rank: 1, user: bob, rating: 1720 }),
	aLeaderboardEntry({ rank: 2, user: carol, rating: 1650 }),
	aLeaderboardEntry({ rank: 2, user: alice, rating: 1650 }),
	aLeaderboardEntry({ rank: 4, user: dave, rating: 1600 }),
	aLeaderboardEntry({ rank: null, user: erin, rating: 1610, provisional: true })
];

describe('Leaderboard', () => {
	it('lists the players with their rank and rating, in server order', async () => {
		await show(aLeaderboardPage({ items: entries, me: entries[2] }));

		await expect.element(table()).toBeVisible();
		const headers = table().getByRole('columnheader');
		expect(headers.elements().map((header) => header.textContent?.trim())).toEqual([
			'Rank',
			'Player',
			'Rating'
		]);
		expect(rows().map(text)).toEqual([
			'#1, gold | bob | 1720',
			'#2, silver | carol | 1650',
			'#2, silver | alice (you) | 1650',
			'#4 | dave | 1600',
			'Provisional players (rating still settling)',
			'— Not ranked | erin | 1610'
		]);
	});

	it('shows tied ranks as given', async () => {
		await show(aLeaderboardPage({ items: entries, me: entries[2] }));
		await expect
			.element(table().getByRole('row', { name: /carol/ }))
			.toHaveTextContent('#2, silver');
		await expect
			.element(table().getByRole('row', { name: /alice/ }))
			.toHaveTextContent('#2, silver');
		await expect.element(table().getByRole('row', { name: /dave/ })).toHaveTextContent('#4');
	});

	it('puts the provisional divider before the first provisional player only', async () => {
		const frank = aUser({ id: 6, username: 'frank' });
		const items = [
			...entries,
			aLeaderboardEntry({ rank: null, user: frank, rating: 1580, provisional: true })
		];
		await show(aLeaderboardPage({ items, me: entries[2] }));

		const divider = table().getByText('Provisional players (rating still settling)');
		await expect.element(divider).toBeVisible();
		// A header for the rows after it
		expect(divider.element().tagName).toBe('TH');
		expect(divider.element().getAttribute('scope')).toBe('rowgroup');
		expect(rows().map(text).indexOf('Provisional players (rating still settling)')).toBe(4);
		expect(
			rows().filter((row) => text(row) === 'Provisional players (rating still settling)')
		).toHaveLength(1);
		await expect
			.element(table().getByRole('row', { name: /frank/ }))
			.toHaveTextContent('— Not ranked');
	});

	it('has no divider without provisional players', async () => {
		await show(aLeaderboardPage({ items: entries.slice(0, 4), me: entries[2] }));
		await expect.element(table()).not.toHaveTextContent('Provisional players');
	});

	it('starts with the divider on a page of provisional players', async () => {
		await show(aLeaderboardPage({ items: entries.slice(4), me: null }), 99);
		expect(text(rows()[0])).toBe('Provisional players (rating still settling)');
	});

	it('highlights my row', async () => {
		await show(aLeaderboardPage({ items: entries, me: entries[2] }));
		const mine = table().getByRole('row', { name: /alice/ });
		await expect.element(mine).toHaveAttribute('aria-current', 'true');
		await expect.element(mine).toHaveClass('bg-accent-soft');
		await expect.element(mine).toHaveTextContent('(you)');
		expect(rows().filter((row) => row.getAttribute('aria-current'))).toHaveLength(1);
	});

	it('pins my position when I am on another page', async () => {
		const me = aLeaderboardEntry({ rank: 12, user: alice, rating: 1532 });
		await show(aLeaderboardPage({ items: entries.filter((e) => e.user !== alice), me }));
		await expect.element(page.getByText('You · #12 · 1532')).toBeVisible();
	});

	it('pins a provisional position without a rank', async () => {
		const me = aLeaderboardEntry({ rank: null, user: alice, rating: 1490, provisional: true });
		await show(aLeaderboardPage({ items: entries.slice(0, 2), me }));
		await expect.element(page.getByText('You · Provisional · 1490')).toBeVisible();
	});

	it("pins nothing when I'm on this page", async () => {
		await show(aLeaderboardPage({ items: entries, me: entries[2] }));
		await expect.element(page.getByText(/^You ·/)).not.toBeInTheDocument();
	});

	it("pins nothing when I'm not rated", async () => {
		await show(aLeaderboardPage({ items: entries.slice(0, 2), me: null }));
		await expect.element(table()).toBeVisible();
		await expect.element(page.getByText(/^You ·/)).not.toBeInTheDocument();
	});

	it('links to the other pages', async () => {
		await show(
			aLeaderboardPage({ items: entries, me: entries[2], count: 120, page: 2, num_pages: 3 })
		);
		await expect.element(page.getByText('Page 2 of 3')).toBeVisible();
		await expect
			.element(page.getByRole('link', { name: 'Previous' }))
			.toHaveAttribute('href', '/stats/7');
		await expect
			.element(page.getByRole('link', { name: 'Next' }))
			.toHaveAttribute('href', '/stats/7?page=3');
	});

	it('says when a page is past the end, with a link to the first', async () => {
		await show(aLeaderboardPage({ items: [], me: entries[2], count: 30, page: 9 }));
		await expect.element(page.getByText('This page is empty.')).toBeVisible();
		await expect
			.element(page.getByRole('link', { name: 'First page' }))
			.toHaveAttribute('href', '/stats/7');
		await expect.element(table()).not.toBeInTheDocument();
	});

	it('says when nobody has a rating yet', async () => {
		await show(aLeaderboardPage({ items: [], me: null, count: 0 }));
		await expect.element(page.getByText('Nobody has a rating in Tennis yet.')).toBeVisible();
		await expect.element(table()).not.toBeInTheDocument();
	});

	it('right-aligns the ratings in tabular figures', async () => {
		await show(aLeaderboardPage({ items: entries, me: entries[2] }));
		const rating = table().getByRole('cell', { name: '1720' });
		const style = getComputedStyle(rating.element());
		expect(style.textAlign).toBe('right');
		expect(style.fontVariantNumeric).toBe('tabular-nums');
	});

	it('fits a narrow phone with large text', async () => {
		await page.viewport(320, 640);
		document.documentElement.style.fontSize = '200%';
		onTestFinished(() => void (document.documentElement.style.fontSize = ''));
		const long = aUser({ id: 8, username: 'an_extraordinarily_long_username_indeed' });
		await show(
			aLeaderboardPage({
				items: [
					...entries,
					aLeaderboardEntry({ rank: null, user: long, provisional: true })
				],
				me: entries[2],
				num_pages: 2
			})
		);
		// Measure in the app's font. Until it has loaded, the text is laid out in a fallback font,
		// whose widths depend on the system, and the result on how quickly the font loads
		await document.fonts.load('1em "Gabarito Variable"');
		expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(320);
	});
});
