import { describe, expect, it } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import type { MatchHistoryPageOut } from '#lib/api/client.ts';
import { aHistoryPage, aMatchSummary, aQueueRef } from '#lib/testing/fixtures.ts';
import HistoryList from './HistoryList.svelte';

type Filter = { id: number; name: string | null } | null;

const show = (history: MatchHistoryPageOut, filter: Filter = null) =>
	render(HistoryList, { props: { history, filter } });

const doubles = aQueueRef({ id: 2, name: 'Doubles', game: { id: 1, name: 'Tennis' } });

const won = aMatchSummary({ id: 11, rating_after: 1532, provisional: false, rating_delta: 12 });
const lostProvisional = aMatchSummary({
	id: 10,
	queue: doubles,
	rating_after: 1490,
	provisional: true,
	rating_delta: -8
});
const legacy = aMatchSummary({
	id: 9,
	concluded_at: null,
	rating_after: null,
	provisional: null,
	rating_delta: null
});
const toReport = aMatchSummary({
	id: 14,
	status: 'awaiting_scores',
	concluded_at: null,
	rating_after: null,
	provisional: null,
	rating_delta: null
});
const toConfirm = aMatchSummary({
	id: 13,
	status: 'awaiting_confirmation',
	needs_my_confirmation: true,
	concluded_at: null,
	rating_after: null,
	provisional: null,
	rating_delta: null
});
const confirmed = aMatchSummary({ ...toConfirm, id: 12, needs_my_confirmation: false });

/** The row of match `id`: a link to its room. */
const row = (id: number) => {
	const link = document.querySelector(`a[href="/matches/${id}"]`);
	if (!link) throw new Error(`No row links to match ${id}`);
	return page.elementLocator(link);
};

describe('HistoryList', () => {
	it('lists my matches, each linking to its room', async () => {
		await show(aHistoryPage({ items: [won, lostProvisional] }));
		const items = page.getByRole('listitem');
		expect(items.elements()).toHaveLength(2);
		await expect.element(items.first()).toHaveTextContent('Tennis · Singles');
		await expect.element(items.nth(1)).toHaveTextContent('Tennis · Doubles');
		await expect.element(row(11)).toBeVisible();
		await expect.element(row(10)).toBeVisible();
	});

	it('shows my rating after a finished match, and the change', async () => {
		await show(aHistoryPage({ items: [won, lostProvisional] }));
		await expect.element(row(11)).toHaveTextContent('1532');
		await expect.element(row(11)).toHaveTextContent('up 12');
		await expect.element(row(11).getByText('Provisional')).not.toBeInTheDocument();
		await expect.element(row(10)).toHaveTextContent('1490');
		await expect.element(row(10)).toHaveTextContent('down 8');
		await expect.element(row(10).getByText('Provisional')).toBeVisible();
	});

	it('shows a dash for a match rated before changes were stored', async () => {
		await show(aHistoryPage({ items: [legacy] }));
		await expect.element(row(9)).toHaveTextContent('unknown');
		await expect.element(row(9)).not.toHaveTextContent('No rating yet');
	});

	it('dates a match by when it concluded, or else when it was created', async () => {
		await show(aHistoryPage({ items: [won, toReport] }));
		const times = document.querySelectorAll('time');
		expect(times[0].getAttribute('datetime')).toBe(won.concluded_at);
		expect(times[1].getAttribute('datetime')).toBe(toReport.created_at);
	});

	it('asks for my action only when a match needs it', async () => {
		await show(aHistoryPage({ items: [toReport, toConfirm, confirmed] }));

		const report = row(14).getByText('Report score');
		await expect.element(report).toHaveClass('bg-accent-soft');
		const confirm = row(13).getByText('Confirm result');
		await expect.element(confirm).toHaveClass('bg-accent-soft');
		// I already confirmed this one: nothing to do but wait
		const waiting = row(12).getByText('Waiting for others');
		await expect.element(waiting).toHaveClass('bg-surface-2');
		await expect.element(row(12)).not.toHaveTextContent('up');
	});

	it('links to the other pages, keeping the filter', async () => {
		await show(aHistoryPage({ items: [won], count: 45, page: 2, num_pages: 3 }), {
			id: 4,
			name: 'Tennis'
		});
		await expect.element(page.getByText('Page 2 of 3')).toBeVisible();
		await expect
			.element(page.getByRole('link', { name: 'Previous' }))
			.toHaveAttribute('href', '/history?game=4');
		await expect
			.element(page.getByRole('link', { name: 'Next' }))
			.toHaveAttribute('href', '/history?game=4&page=3');
	});

	it('says when I have no matches yet', async () => {
		await show(aHistoryPage({ items: [], count: 0 }));
		await expect.element(page.getByText('No matches yet.')).toBeVisible();
		await expect
			.element(page.getByRole('link', { name: 'Find a match' }))
			.toHaveAttribute('href', '/play');
	});

	it('says when I have no matches in the chosen game', async () => {
		await show(aHistoryPage({ items: [], count: 0 }), { id: 4, name: 'Darts' });
		await expect.element(page.getByText('No Darts matches yet.')).toBeVisible();
		await expect
			.element(page.getByRole('link', { name: 'Show all games' }))
			.toHaveAttribute('href', '/history');
	});

	it("says so for a game it doesn't know", async () => {
		await show(aHistoryPage({ items: [], count: 0 }), { id: 99, name: null });
		await expect.element(page.getByText('No matches in this game yet.')).toBeVisible();
	});

	it('says when a page is past the end, with a link to the first', async () => {
		await show(aHistoryPage({ items: [], count: 30, page: 7, num_pages: 2 }), {
			id: 4,
			name: 'Tennis'
		});
		await expect.element(page.getByText('Nothing on this page.')).toBeVisible();
		await expect
			.element(page.getByRole('link', { name: 'First page' }))
			.toHaveAttribute('href', '/history?game=4');
	});
});
