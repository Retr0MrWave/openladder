/**
 * The rating graph's arithmetic, apart from its markup so Node can test it: the scales, the
 * paths, the ticks, the labels and the summary sentence.
 *
 * x is the match's position in the series, not its date. A rating only changes at a match, so
 * even spacing shows every change, while a time axis would squeeze an evening of matches into a
 * vertical smear and stretch the days between them.
 */
import { scaleLinear, type ScaleLinear } from 'd3-scale';
import { area, line } from 'd3-shape';
import type { RatingPointOut } from '#lib/api/client.ts';
import { formatDelta } from '#lib/format.ts';
import { START_RATING } from './summary.ts';

export { START_RATING };

export type Margin = { top: number; right: number; bottom: number; left: number };

/** The least room around the plot for its labels, in px: what they take at the default text size. */
export const MARGIN: Readonly<Margin> = { top: 12, right: 12, bottom: 28, left: 44 };

/** The least gap between a label and the plot, in px. */
const LABEL_GAP = 8;

/** Every point gets a dot up to this many; above it, only the active one does. */
export const MAX_DOTS = 60;

/** The y axis spans at least this many rating points, so a flat series isn't a zero-height one. */
const MIN_SPAN = 20;

/** The most labels on the y axis. */
const MAX_TICKS = 5;

export type Scale = ScaleLinear<number, number>;
export type Scales = { x: Scale; y: Scale; ticks: number[] };

/**
 * The y axis for `ratings`: their extent, widened to `MIN_SPAN` around its middle when narrower,
 * then rounded out to the labels, so the top and bottom labels sit at its ends. It has 3 to 5
 * labels: d3's tick count is only a hint, so this lowers it until there are few enough.
 */
export function ratingAxis(ratings: readonly number[]): {
	domain: [number, number];
	ticks: number[];
} {
	let low = ratings.length > 0 ? Math.min(...ratings) : START_RATING;
	let high = ratings.length > 0 ? Math.max(...ratings) : START_RATING;
	if (high - low < MIN_SPAN) {
		const middle = (low + high) / 2;
		low = middle - MIN_SPAN / 2;
		high = middle + MIN_SPAN / 2;
	}
	for (let count = MAX_TICKS; ; count--) {
		const scale = scaleLinear().domain([low, high]).nice(count);
		const ticks = scale.ticks(count);
		if (ticks.length <= MAX_TICKS || count === 1) {
			const [niceLow, niceHigh] = scale.domain();
			return { domain: [niceLow, niceHigh], ticks };
		}
	}
}

/** The labels' sizes as they render, in px: the widest y label, both dates and a line's height. */
export type LabelSizes = {
	tickWidth: number;
	firstWidth: number;
	lastWidth: number;
	lineHeight: number;
};

export type Layout = {
	margin: Margin;
	/** The gap between a label and the plot, in px. */
	gap: number;
	/** The rows the first and last dates take under the plot. */
	dateRows: 1 | 2;
};

/**
 * The room around a `width` px wide plot for labels of these sizes. The labels follow the text
 * size, so at 200 % text fixed margins would clip the y labels and run the dates into each other.
 * It is never less than `MARGIN`. The first and last dates share a row when they fit side by side
 * under the plot (always, with one `point`), and take a row each otherwise.
 */
export function chartLayout(labels: LabelSizes, width: number, points: number): Layout {
	const gap = Math.max(LABEL_GAP, labels.lineHeight / 2);
	const left = Math.max(MARGIN.left, Math.ceil(labels.tickWidth + 1.5 * gap));
	const room = width - MARGIN.right - left;
	const dateRows = points < 2 || labels.firstWidth + gap + labels.lastWidth <= room ? 1 : 2;
	const margin = {
		// The top y label is centred on the top of the plot
		top: Math.max(MARGIN.top, Math.ceil(labels.lineHeight / 2)),
		right: MARGIN.right,
		bottom: Math.max(MARGIN.bottom, Math.ceil(gap + dateRows * labels.lineHeight)),
		left
	};
	return { margin, gap, dateRows };
}

/**
 * The scales for `ratings`, oldest first, in a `width` × `height` box with `margin` around the
 * plot. One point sits mid-way.
 */
export function chartScales(
	ratings: readonly number[],
	width: number,
	height: number,
	margin: Readonly<Margin> = MARGIN
): Scales {
	const last = ratings.length - 1;
	const { domain, ticks } = ratingAxis(ratings);
	const x = scaleLinear()
		.domain(last > 0 ? [0, last] : [-1, 1])
		.range([margin.left, Math.max(margin.left, width - margin.right)]);
	const y = scaleLinear()
		.domain(domain)
		.range([Math.max(margin.top, height - margin.bottom), margin.top]);
	return { x, y, ticks };
}

/** The line through every rating, in order. Straight segments: nothing happens between matches. */
export function linePath(ratings: readonly number[], { x, y }: Scales): string {
	return (
		line<number>()
			.x((_, index) => x(index))
			.y((rating) => y(rating))(ratings) ?? ''
	);
}

/** The area under the line, down to the bottom of the plot. */
export function areaPath(ratings: readonly number[], { x, y }: Scales): string {
	return (
		area<number>()
			.x((_, index) => x(index))
			.y0(y.range()[0])
			.y1((rating) => y(rating))(ratings) ?? ''
	);
}

/** Whether the starting rating's reference line falls inside the axis. */
export function showsStart([low, high]: readonly number[]): boolean {
	return low <= START_RATING && START_RATING <= high;
}

/** The index of the point nearest to `px` along x, for `count` points. */
export function nearestIndex(x: Scale, px: number, count: number): number {
	if (count <= 1) return 0;
	return Math.min(count - 1, Math.max(0, Math.round(x.invert(px))));
}

/** When the match counts as played: when it concluded, or else when it was created. */
export function pointDate(point: Pick<RatingPointOut, 'concluded_at' | 'created_at'>): string {
	return point.concluded_at ?? point.created_at;
}

/**
 * Whether the points' dates need their year: when they span more than one calendar year, or
 * when they all fall in another year than `today`'s.
 */
export function needsYear(
	points: readonly Pick<RatingPointOut, 'concluded_at' | 'created_at'>[],
	today = new Date()
): boolean {
	const years = new Set(points.map((point) => new Date(pointDate(point)).getFullYear()));
	return years.size > 1 || (years.size === 1 && !years.has(today.getFullYear()));
}

/** `12 Oct`, or `12 Oct 2026` with the year. */
export function shortDate(
	iso: string,
	withYear = false,
	locale?: string,
	timeZone?: string
): string {
	const format = new Intl.DateTimeFormat(locale, {
		day: 'numeric',
		month: 'short',
		year: withYear ? 'numeric' : undefined,
		timeZone
	});
	return format.format(new Date(iso));
}

/** The tooltip's text for a point: `12 Oct · 1512 (+12)`. */
export function pointLabel(
	point: RatingPointOut,
	withYear = false,
	locale?: string,
	timeZone?: string
): string {
	const date = shortDate(pointDate(point), withYear, locale, timeZone);
	return `${date} · ${point.rating} (${formatDelta(point.rating_delta)})`;
}

/** The graph's text alternative, shown as its caption. */
export function chartSummary(
	points: readonly Pick<RatingPointOut, 'rating'>[],
	gameName: string
): string {
	const ratings = points.map((point) => point.rating);
	if (ratings.length === 0) return `Play a match in ${gameName} to start your graph.`;
	if (ratings.length === 1) {
		return `${ratings[0]} after your first rated match. Play more to see a trend.`;
	}
	const first = ratings[0];
	const last = ratings[ratings.length - 1];
	return (
		`Your last ${ratings.length} rated matches in ${gameName}: from ${first} to ${last}; ` +
		`highest ${Math.max(...ratings)}, lowest ${Math.min(...ratings)}.`
	);
}
