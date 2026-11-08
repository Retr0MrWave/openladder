/**
 * Everything the UI shows for a number or a date. Dates and relative times use `Intl` with the
 * browser's locale; the words around them stay English.
 */

/** The "about 10 matches" in the copy: how long a new rating takes to settle. */
export const SETTLE_MATCHES = 10;

const MINUTE = 60;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const WEEK = 7 * DAY;
const MONTH = 30 * DAY;
const YEAR = 365 * DAY;

/** U+2212, as wide as the plus sign in tabular figures. */
const MINUS = '−';

function wholeSeconds(seconds: number) {
	return Math.max(0, Math.floor(seconds));
}

/** A running time: `1:35`, and `1:02:03` from an hour. */
export function formatDuration(seconds: number): string {
	const total = wholeSeconds(seconds);
	const hours = Math.floor(total / HOUR);
	const minutes = Math.floor((total % HOUR) / MINUTE);
	const rest = String(total % MINUTE).padStart(2, '0');
	return hours > 0
		? `${hours}:${String(minutes).padStart(2, '0')}:${rest}`
		: `${minutes}:${rest}`;
}

function plural(count: number, unit: string) {
	return `${count} ${unit}${count === 1 ? '' : 's'}`;
}

/** A running time for screen readers: `1 minute 23 seconds`. */
export function formatDurationWords(seconds: number): string {
	const total = wholeSeconds(seconds);
	const parts = [
		[Math.floor(total / HOUR), 'hour'],
		[Math.floor((total % HOUR) / MINUTE), 'minute'],
		[total % MINUTE, 'second']
	] as const;
	const named = parts.filter(([count]) => count > 0).map(([count, unit]) => plural(count, unit));
	return named.length > 0 ? named.join(' ') : plural(0, 'second');
}

/** A rating change: `+12`, `−8`, `±0`. */
export function formatDelta(delta: number): string {
	if (delta === 0) return '±0';
	return delta > 0 ? `+${delta}` : `${MINUS}${-delta}`;
}

/** `11 – 7`, in team order. */
export function formatScoreLine(scores: readonly number[]): string {
	return scores.join(' – ');
}

/** A match format: `2 v 2`, `1 v 1 v 1`, `1 v 2`. */
export function formatTeamSizes(sizes: readonly number[]): string {
	return sizes.join(' v ');
}

/** `#3 of 12`. */
export function formatRank(rank: number, playersRanked: number): string {
	return `#${rank} of ${playersRanked}`;
}

/** The absolute date and time, for a `title`. */
export function formatDate(iso: string, locale?: string, timeZone?: string): string {
	const format = new Intl.DateTimeFormat(locale, {
		dateStyle: 'medium',
		timeStyle: 'short',
		timeZone
	});
	return format.format(new Date(iso));
}

/** How long ago `iso` was: "3 min. ago", "yesterday". Under a minute, either way, is "now". */
export function formatRelative(iso: string, now = Date.now(), locale?: string): string {
	const seconds = (Date.parse(iso) - now) / 1000;
	const size = Math.abs(seconds);
	const format = new Intl.RelativeTimeFormat(locale, { numeric: 'auto', style: 'short' });
	const count = (unit: number) => Math.trunc(seconds / unit);

	if (size < MINUTE) return format.format(0, 'second');
	if (size < HOUR) return format.format(count(MINUTE), 'minute');
	if (size < DAY) return format.format(count(HOUR), 'hour');
	if (size < WEEK) return format.format(count(DAY), 'day');
	if (size < MONTH) return format.format(count(WEEK), 'week');
	if (size < YEAR) return format.format(count(MONTH), 'month');
	return format.format(count(YEAR), 'year');
}
