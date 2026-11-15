import { describe, expect, it } from 'vitest';
import {
	areaPath,
	chartScales,
	chartSummary,
	linePath,
	MARGIN,
	nearestIndex,
	needsYear,
	pointDate,
	pointLabel,
	ratingAxis,
	shortDate,
	showsStart,
	START_RATING
} from './chart';

const WIDTH = 344;
const HEIGHT = 200;

/** The coordinates in an SVG path, as [x, y] pairs. */
function coordinates(path: string): [number, number][] {
	const numbers = path.match(/-?\d+(\.\d+)?(e-?\d+)?/g)?.map(Number) ?? [];
	return Array.from({ length: numbers.length / 2 }, (_, i) => [
		numbers[2 * i],
		numbers[2 * i + 1]
	]);
}

describe('the scales', () => {
	it('spread the points evenly across the plot, oldest on the left', () => {
		const { x } = chartScales([1500, 1512, 1524], WIDTH, HEIGHT);
		expect(x(0)).toBe(MARGIN.left);
		expect(x(2)).toBe(WIDTH - MARGIN.right);
		expect(x(1)).toBe((MARGIN.left + WIDTH - MARGIN.right) / 2);
	});

	it('put a single point in the middle', () => {
		const { x } = chartScales([1512], WIDTH, HEIGHT);
		expect(x(0)).toBe((MARGIN.left + WIDTH - MARGIN.right) / 2);
	});

	it('put higher ratings higher up, inside the plot', () => {
		const { y } = chartScales([1488, 1580], WIDTH, HEIGHT);
		expect(y(1580)).toBeLessThan(y(1488));
		expect(y(1580)).toBeGreaterThanOrEqual(MARGIN.top);
		expect(y(1488)).toBeLessThanOrEqual(HEIGHT - MARGIN.bottom);
	});

	it("don't turn negative before the plot has a size", () => {
		const { x, y } = chartScales([1500, 1512], 0, 0);
		expect(x.range()[1]).toBeGreaterThanOrEqual(x.range()[0]);
		expect(y.range()[0]).toBeGreaterThanOrEqual(y.range()[1]);
	});
});

describe('ratingAxis', () => {
	it('covers every rating, rounded out to its labels', () => {
		const { domain, ticks } = ratingAxis([1488, 1548, 1580, 1562]);
		expect(domain[0]).toBeLessThanOrEqual(1488);
		expect(domain[1]).toBeGreaterThanOrEqual(1580);
		expect(ticks[0]).toBe(domain[0]);
		expect(ticks.at(-1)).toBe(domain[1]);
	});

	it('pads a flat series, so nothing divides by zero', () => {
		const { domain } = ratingAxis([1512, 1512, 1512]);
		expect(domain[0]).toBeLessThanOrEqual(1502);
		expect(domain[1]).toBeGreaterThanOrEqual(1522);

		const scales = chartScales([1512, 1512], WIDTH, HEIGHT);
		expect(Number.isNaN(scales.y(1512))).toBe(false);
		expect(linePath([1512, 1512], scales)).not.toMatch(/NaN/);
	});

	it('pads a single point, and a nearly flat series', () => {
		for (const ratings of [[1512], [1500, 1503]]) {
			const { domain } = ratingAxis(ratings);
			expect(domain[1] - domain[0]).toBeGreaterThanOrEqual(20);
			expect(domain[0]).toBeLessThan(Math.min(...ratings));
			expect(domain[1]).toBeGreaterThan(Math.max(...ratings));
		}
	});

	it.each([
		[[1488, 1580]],
		[[1512, 1512]],
		[[1500, 1503]],
		[[1490, 1513]],
		[[1200, 2400]],
		[[1488, 1700]],
		[[1400, 1600]],
		[[870, 2950]]
	])('labels %j with 3 to 5 round numbers inside the axis', (ratings) => {
		const { domain, ticks } = ratingAxis(ratings);
		expect(ticks.length).toBeGreaterThanOrEqual(3);
		expect(ticks.length).toBeLessThanOrEqual(5);
		for (const tick of ticks) {
			expect(tick).toBeGreaterThanOrEqual(domain[0]);
			expect(tick).toBeLessThanOrEqual(domain[1]);
			expect(Number.isInteger(tick)).toBe(true);
		}
	});
});

describe('the paths', () => {
	it('draw one point per rating, in the given order', () => {
		const ratings = [1512, 1524, 1512, 1536];
		const scales = chartScales(ratings, WIDTH, HEIGHT);
		const points = coordinates(linePath(ratings, scales));
		expect(points).toHaveLength(ratings.length);
		points.forEach(([px, py], index) => {
			expect(px).toBeCloseTo(scales.x(index));
			expect(py).toBeCloseTo(scales.y(ratings[index]));
		});
	});

	it('fill the area down to the bottom of the plot', () => {
		const ratings = [1512, 1524];
		const scales = chartScales(ratings, WIDTH, HEIGHT);
		const ys = coordinates(areaPath(ratings, scales)).map(([, py]) => py);
		expect(Math.max(...ys)).toBeCloseTo(HEIGHT - MARGIN.bottom);
	});

	it('are empty without points', () => {
		const scales = chartScales([], WIDTH, HEIGHT);
		expect(linePath([], scales)).toBe('');
	});
});

describe('showsStart', () => {
	it('shows the starting rating only inside the axis', () => {
		expect(showsStart([1480, 1600])).toBe(true);
		expect(showsStart([START_RATING, 1600])).toBe(true);
		expect(showsStart([1400, START_RATING])).toBe(true);
		expect(showsStart([1520, 1600])).toBe(false);
		expect(showsStart([1300, 1480])).toBe(false);
	});
});

describe('nearestIndex', () => {
	const { x } = chartScales([1500, 1512, 1524, 1536, 1548], WIDTH, HEIGHT);

	it('picks the nearest point', () => {
		expect(nearestIndex(x, x(2), 5)).toBe(2);
		expect(nearestIndex(x, x(2) + 1, 5)).toBe(2);
		expect(nearestIndex(x, (x(2) + x(3)) / 2 + 1, 5)).toBe(3);
	});

	it('stops at the first and last points', () => {
		expect(nearestIndex(x, 0, 5)).toBe(0);
		expect(nearestIndex(x, -50, 5)).toBe(0);
		expect(nearestIndex(x, WIDTH, 5)).toBe(4);
		expect(nearestIndex(x, WIDTH * 3, 5)).toBe(4);
	});

	it('always picks a lone point', () => {
		const lone = chartScales([1512], WIDTH, HEIGHT).x;
		expect(nearestIndex(lone, 0, 1)).toBe(0);
		expect(nearestIndex(lone, WIDTH, 1)).toBe(0);
	});
});

describe('the labels', () => {
	const point = {
		match_id: 7,
		created_at: '2026-10-12T18:00:00Z',
		concluded_at: '2026-10-12T18:30:00Z',
		rating: 1512,
		provisional: false,
		rating_delta: 12
	};

	it('date a point by when it concluded, or else when it was created', () => {
		expect(pointDate(point)).toBe('2026-10-12T18:30:00Z');
		expect(pointDate({ ...point, concluded_at: null })).toBe('2026-10-12T18:00:00Z');
	});

	it('write short dates, with the year when asked', () => {
		expect(shortDate('2026-10-12T18:30:00Z', false, 'en-GB', 'UTC')).toBe('12 Oct');
		expect(shortDate('2026-10-12T18:30:00Z', true, 'en-GB', 'UTC')).toBe('12 Oct 2026');
	});

	it('give the date, rating and change for the tooltip', () => {
		expect(pointLabel(point, false, 'en-GB', 'UTC')).toBe('12 Oct · 1512 (+12)');
		expect(pointLabel({ ...point, rating_delta: -8 }, false, 'en-GB', 'UTC')).toBe(
			'12 Oct · 1512 (−8)'
		);
	});

	it('add the year when the points span more than one, or are from another year', () => {
		const today = new Date('2026-11-16T12:00:00Z');
		const at = (created_at: string) => ({ created_at, concluded_at: null });
		expect(needsYear([at('2026-01-02T12:00:00Z'), at('2026-06-01T12:00:00Z')], today)).toBe(
			false
		);
		expect(needsYear([at('2025-06-01T12:00:00Z'), at('2026-06-01T12:00:00Z')], today)).toBe(
			true
		);
		expect(needsYear([at('2025-06-01T12:00:00Z'), at('2025-07-01T12:00:00Z')], today)).toBe(
			true
		);
		expect(needsYear([], today)).toBe(false);
	});
});

describe('chartSummary', () => {
	it('sums up many points', () => {
		const ratings = [1548, 1580, 1488, 1562];
		expect(
			chartSummary(
				ratings.map((rating) => ({ rating })),
				'Tennis'
			)
		).toBe(
			'Your last 4 rated matches in Tennis: from 1548 to 1562; highest 1580, lowest 1488.'
		);
	});

	it('explains a single point', () => {
		expect(chartSummary([{ rating: 1512 }], 'Tennis')).toBe(
			'1512 after your first rated match. Play more to see a trend.'
		);
	});

	it('invites a first match without points', () => {
		expect(chartSummary([], 'Tennis')).toBe('Play a match in Tennis to start your graph.');
	});
});
