import { beforeEach, describe, expect, it, onTestFinished } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import type { RatingPointOut } from '#lib/api/client.ts';
import { aRatingHistory } from '#lib/testing/fixtures.ts';
import { needsYear, pointLabel, shortDate, START_RATING } from './chart';
import RatingChart from './RatingChart.svelte';

const show = (points: RatingPointOut[], gameName = 'Tennis') =>
	render(RatingChart, { props: { points, gameName } });

const dots = () => document.querySelectorAll('[data-dot]');
const line = () => document.querySelector('[data-line]');
const target = () => document.querySelector<SVGRectElement>('[data-target]')!;
const tooltipLink = () => page.getByRole('link', { name: 'Open match' });

/** The lines `node`'s text wraps onto. */
function lineCount(node: Node): number {
	const range = document.createRange();
	range.selectNodeContents(node);
	return new Set([...range.getClientRects()].map((rect) => Math.round(rect.top))).size;
}

/** Whether two boxes overlap. */
const intersect = (a: DOMRect, b: DOMRect) =>
	a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;

/** Each SVG label's box, by its text. */
const svgLabels = () =>
	[...document.querySelectorAll('svg text')].map((text) => ({
		text: text.textContent!.trim(),
		box: text.getBoundingClientRect()
	}));

/** A pointer at the `index`th of `count` points, moved the way a mouse or a finger does. */
function pointAt(
	index: number,
	count: number,
	type: 'pointermove' | 'pointerdown' = 'pointermove',
	pointerType = 'mouse'
) {
	const svg = target().ownerSVGElement!.getBoundingClientRect();
	const left = 44; // MARGIN.left
	const right = svg.width - 12; // MARGIN.right
	const x = count > 1 ? left + ((right - left) * index) / (count - 1) : (left + right) / 2;
	target().dispatchEvent(
		new PointerEvent(type, {
			bubbles: true,
			clientX: svg.left + x,
			clientY: svg.top + svg.height / 2,
			pointerType
		})
	);
}

beforeEach(async () => {
	await page.viewport(414, 800);
});

describe('RatingChart', () => {
	it('invites a first match without points', async () => {
		await show([]);
		await expect
			.element(page.getByText('Play a match in Tennis to start your graph.'))
			.toBeVisible();
		await expect.element(page.getByRole('figure')).not.toBeInTheDocument();
	});

	it('shows one point as a dot, with no line', async () => {
		const [point] = aRatingHistory(1).points;
		await show([point]);
		await expect
			.element(page.getByRole('figure'))
			.toHaveAccessibleName('1512 after your first rated match. Play more to see a trend.');
		expect(dots()).toHaveLength(1);
		expect(line()).toBeNull();
	});

	it('sums up the points in its caption', async () => {
		const points = [1548, 1580, 1488, 1562].map((rating, index) => ({
			...aRatingHistory(4).points[index],
			rating
		}));
		await show(points);
		await expect
			.element(page.getByRole('figure'))
			.toHaveAccessibleName(
				'Your last 4 rated matches in Tennis: from 1548 to 1562; highest 1580, lowest 1488.'
			);
	});

	it('draws a line and a dot per point, up to 60 points', async () => {
		await show(aRatingHistory(50).points);
		expect(dots()).toHaveLength(50);
		expect(line()?.getAttribute('d')).toMatch(/^M/);
	});

	it('draws only the line above 60 points', async () => {
		await show(aRatingHistory(120).points);
		expect(dots()).toHaveLength(0);
		expect(line()).not.toBeNull();
		await expect
			.element(page.getByRole('figure'))
			.toHaveAccessibleName(/^Your last 120 rated matches in Tennis/);
	});

	it('marks the starting rating when it is in view', async () => {
		const points = [1488, 1512, 1530].map((rating, index) => ({
			...aRatingHistory(3).points[index],
			rating
		}));
		await show(points);
		expect(document.querySelector('[data-start]')?.textContent).toContain('Start');
	});

	it('leaves out the starting rating when it is far away', async () => {
		const points = aRatingHistory(3).points.map((point) => ({
			...point,
			rating: point.rating + 500
		}));
		await show(points);
		expect(document.querySelector('[data-start]')).toBeNull();
	});

	it('labels the first and last dates', async () => {
		const points = aRatingHistory(3).points;
		await show(points);
		const labels = [...document.querySelectorAll('svg text')].map((text) =>
			text.textContent?.trim()
		);
		expect(labels).toContain(shortDate(points[0].concluded_at!, needsYear(points)));
		expect(labels).toContain(shortDate(points[2].concluded_at!, needsYear(points)));
	});

	it('adds the year to dates from another year', async () => {
		const points = aRatingHistory(3).points.map((point) => ({
			...point,
			concluded_at: '2019-05-04T12:00:00Z'
		}));
		await show(points);
		const labels = [...document.querySelectorAll('svg text')].map((text) =>
			text.textContent?.trim()
		);
		expect(labels).toContain(shortDate('2019-05-04T12:00:00Z', true));
	});

	describe('with large text', () => {
		beforeEach(async () => {
			// A 320 px phone, less the page's gutters, at 200 % text
			await page.viewport(288, 640);
			document.documentElement.style.fontSize = '200%';
			onTestFinished(() => void (document.documentElement.style.fontSize = ''));
		});

		it('keeps every label inside the drawing, and apart', async () => {
			const points = aRatingHistory(12).points.map((point, index) => ({
				...point,
				// Dates with the year, too long to sit side by side
				concluded_at: index === 0 ? '2024-12-01T12:00:00Z' : '2025-12-31T12:00:00Z'
			}));
			await show(points);
			const svg = document.querySelector('svg')!.getBoundingClientRect();

			// The margins follow the measured labels a frame later
			await expect
				.poll(() => svgLabels().every(({ box }) => box.left >= svg.left - 0.5))
				.toBe(true);
			const labels = svgLabels();
			expect(labels.map(({ text }) => text)).toContain('Start');
			for (const { box } of labels) {
				expect(box.left).toBeGreaterThanOrEqual(svg.left - 0.5);
				expect(box.right).toBeLessThanOrEqual(svg.right + 0.5);
				expect(box.top).toBeGreaterThanOrEqual(svg.top - 0.5);
				expect(box.bottom).toBeLessThanOrEqual(svg.bottom + 0.5);
			}
			labels.forEach((a, i) => {
				for (const b of labels.slice(i + 1)) {
					expect(intersect(a.box, b.box), `${a.text} and ${b.text}`).toBe(false);
				}
			});
		});

		it('puts "Start" under its line when the line is at the top', async () => {
			const points = [1488, 1476, 1490].map((rating, index) => ({
				...aRatingHistory(3).points[index],
				rating
			}));
			await show(points);
			const svg = document.querySelector('svg')!.getBoundingClientRect();
			const line = document.querySelector('[data-start] line')!.getBoundingClientRect();
			const start = svgLabels().find(({ text }) => text === 'Start')!.box;

			expect(points.every(({ rating }) => rating < START_RATING)).toBe(true);
			await expect.poll(() => line.top - svg.top).toBeLessThan(start.top - svg.top);
			expect(start.top).toBeGreaterThanOrEqual(svg.top);
		});
	});

	it('hides the drawing from screen readers', async () => {
		await show(aRatingHistory(3).points);
		expect(document.querySelector('svg')?.getAttribute('aria-hidden')).toBe('true');
	});

	describe('as a table', () => {
		it('lists every point, with its change and a link to its match', async () => {
			const points = aRatingHistory(4).points;
			await show(points);

			const table = page.getByRole('table', {
				name: 'Your rating after each match in Tennis'
			});
			expect(document.querySelector('details')?.open).toBe(false);
			await page.getByText('Show as table').click();
			await expect.element(table).toBeVisible();

			const rows = table.getByRole('row');
			expect(rows.elements()).toHaveLength(points.length + 1); // and the header
			await expect
				.element(rows.nth(1))
				.toHaveTextContent(shortDate(points[0].concluded_at!, needsYear(points)));
			await expect.element(rows.nth(1)).toHaveTextContent('1512');
			await expect.element(rows.nth(1)).toHaveTextContent('up 12');
			await expect.element(rows.nth(3)).toHaveTextContent('down 12');
			await expect
				.element(table.getByRole('link', { name: 'Open match 1' }))
				.toHaveAttribute('href', `/matches/${points[0].match_id}`);
			await expect
				.element(table.getByRole('link', { name: 'Open match 4' }))
				.toHaveAttribute('href', `/matches/${points[3].match_id}`);
		});

		it('marks provisional ratings', async () => {
			await show(aRatingHistory(4).points); // the first 3 are provisional
			await page.getByText('Show as table').click();
			const rows = page.getByRole('table').getByRole('row');
			await expect.element(rows.nth(3)).toHaveTextContent('Provisional');
			await expect.element(rows.nth(4)).not.toHaveTextContent('Provisional');
		});

		it('fits a narrow phone, and scrolls in its own box with large text', async () => {
			// A 320 px phone, less the page's gutters
			await page.viewport(288, 640);
			onTestFinished(() => void (document.documentElement.style.fontSize = ''));
			const points = aRatingHistory(12).points.map((point) => ({
				...point,
				concluded_at: '2025-12-31T12:00:00Z' // with the year
			}));
			await show(points);
			await page.getByText('Show as table').click();
			const table = page.getByRole('table').element();
			const box = table.parentElement!;

			expect(table.getBoundingClientRect().width).toBeLessThanOrEqual(288);

			// A data table may scroll sideways (WCAG 1.4.10), but only inside its box
			document.documentElement.style.fontSize = '200%';
			await expect.poll(() => table.getBoundingClientRect().width).toBeGreaterThan(288);
			expect(box.getBoundingClientRect().right).toBeLessThanOrEqual(288);
			expect(getComputedStyle(box).overflowX).toBe('auto');
			expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(288);
		});

		it('stays open when new points arrive', async () => {
			const screen = await show(aRatingHistory(4).points);
			await page.getByText('Show as table').click();
			await screen.rerender({ points: aRatingHistory(6).points });

			const table = page.getByRole('table');
			await expect.element(table).toBeVisible();
			expect(table.getByRole('row').elements()).toHaveLength(7);
			expect(document.querySelector('details')?.open).toBe(true);
		});
	});

	describe('the tooltip', () => {
		it('shows the point under the pointer, with a link to its match', async () => {
			const points = aRatingHistory(5).points;
			await show(points);

			pointAt(3, 5);
			await expect
				.element(page.getByText(pointLabel(points[3], needsYear(points))))
				.toBeVisible();
			await expect
				.element(tooltipLink())
				.toHaveAttribute('href', `/matches/${points[3].match_id}`);
			expect(document.querySelector('[data-active]')).not.toBeNull();

			pointAt(0, 5);
			await expect
				.element(page.getByText(pointLabel(points[0], needsYear(points))))
				.toBeVisible();
			await expect
				.element(tooltipLink())
				.toHaveAttribute('href', `/matches/${points[0].match_id}`);
		});

		it('stays open while the pointer moves onto it, and closes when it leaves both', async () => {
			const points = aRatingHistory(5).points;
			await show(points);

			await page.elementLocator(target()).hover({ force: true });
			const label = page.getByText(pointLabel(points[2], needsYear(points))); // the middle one
			await expect.element(label).toBeVisible();

			await tooltipLink().hover();
			await expect.element(label).toBeVisible();
			await expect
				.element(tooltipLink())
				.toHaveAttribute('href', `/matches/${points[2].match_id}`);

			await page
				.getByRole('figure')
				.getByText(/^Your last 5/)
				.hover();
			await expect.element(label).not.toBeInTheDocument();
		});

		it('keeps its link working', async () => {
			const points = aRatingHistory(5).points;
			await show(points);
			await page.elementLocator(target()).hover({ force: true });
			await tooltipLink().hover();

			let clicked: string | null = null;
			tooltipLink()
				.element()
				.addEventListener('click', (event) => {
					event.preventDefault();
					clicked = (event.currentTarget as HTMLAnchorElement).getAttribute('href');
				});
			await tooltipLink().click();
			expect(clicked).toBe(`/matches/${points[2].match_id}`);
		});

		it('closes on Escape', async () => {
			const points = aRatingHistory(5).points;
			await show(points);
			pointAt(1, 5);
			await expect.element(tooltipLink()).toBeVisible();

			await userEvent.keyboard('{Escape}');
			await expect.element(tooltipLink()).not.toBeInTheDocument();
		});

		it('stays after a tap until the next tap outside', async () => {
			const points = aRatingHistory(5).points;
			await show(points);
			pointAt(4, 5, 'pointerdown', 'touch');
			target().dispatchEvent(new PointerEvent('pointerleave', { pointerType: 'touch' }));
			target()
				.closest('[role="presentation"]')!
				.dispatchEvent(new PointerEvent('pointerleave', { pointerType: 'touch' }));
			await expect
				.element(page.getByText(pointLabel(points[4], needsYear(points))))
				.toBeVisible();

			document.body.dispatchEvent(
				new PointerEvent('pointerdown', { bubbles: true, pointerType: 'touch' })
			);
			await expect.element(tooltipLink()).not.toBeInTheDocument();
		});

		it('follows its match when new points arrive', async () => {
			const points = aRatingHistory(5).points;
			const screen = await show(points);
			pointAt(4, 5);
			await expect
				.element(page.getByText(pointLabel(points[4], needsYear(points))))
				.toBeVisible();

			// Two older points scrolled out of the window: the match is still there
			const later = aRatingHistory(7).points.slice(2);
			await screen.rerender({ points: later });
			await expect
				.element(tooltipLink())
				.toHaveAttribute('href', `/matches/${points[4].match_id}`);
		});

		it('fits its text on the latest point, opened there first by a tap', async () => {
			// The right edge, where it has the least room, before it was ever measured
			const points = aRatingHistory(20).points;
			await show(points);
			const area = target().closest('[role="presentation"]')!.getBoundingClientRect();
			pointAt(19, 20, 'pointerdown', 'touch');

			const label = page.getByText(pointLabel(points[19], needsYear(points)));
			await expect.element(label).toBeVisible();
			await expect.poll(() => lineCount(label.element())).toBe(1);
			const box = tooltipLink().element().parentElement!.getBoundingClientRect();
			expect(box.right).toBeLessThanOrEqual(area.right + 0.5);
			// Its text, apart from the icon
			expect(lineCount(tooltipLink().element().firstChild!)).toBe(1);
		});

		it('stays inside the plot at the edges', async () => {
			const points = aRatingHistory(5).points;
			await show(points);
			const area = target().closest('[role="presentation"]')!.getBoundingClientRect();
			for (const index of [0, 4]) {
				pointAt(index, 5);
				await expect.element(tooltipLink()).toBeVisible();
				const box = tooltipLink().element().parentElement!.getBoundingClientRect();
				expect(box.left).toBeGreaterThanOrEqual(area.left - 0.5);
				expect(box.right).toBeLessThanOrEqual(area.right + 0.5);
			}
		});
	});
});
