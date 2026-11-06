import { describe, expect, it } from 'vitest';
import {
	formatDate,
	formatDelta,
	formatDuration,
	formatDurationWords,
	formatRank,
	formatRelative,
	formatScoreLine,
	formatTeamSizes,
	SETTLE_MATCHES
} from './format';

describe('formatDuration', () => {
	it.each([
		[0, '0:00'],
		[5, '0:05'],
		[59, '0:59'],
		[95, '1:35'],
		[600, '10:00'],
		[3599, '59:59'],
		[3600, '1:00:00'],
		[3723, '1:02:03'],
		[36000, '10:00:00']
	])('%d s is %s', (seconds, text) => {
		expect(formatDuration(seconds)).toBe(text);
	});

	it('drops fractions and never shows a negative time', () => {
		expect(formatDuration(95.9)).toBe('1:35');
		expect(formatDuration(-3)).toBe('0:00');
	});
});

describe('formatDurationWords', () => {
	it.each([
		[0, '0 seconds'],
		[1, '1 second'],
		[45, '45 seconds'],
		[60, '1 minute'],
		[83, '1 minute 23 seconds'],
		[3600, '1 hour'],
		[3661, '1 hour 1 minute 1 second'],
		[7325, '2 hours 2 minutes 5 seconds']
	])('%d s is "%s"', (seconds, text) => {
		expect(formatDurationWords(seconds)).toBe(text);
	});
});

describe('formatDelta', () => {
	it('signs a change, with a real minus sign', () => {
		expect(formatDelta(12)).toBe('+12');
		expect(formatDelta(-8)).toBe('−8');
		expect(formatDelta(0)).toBe('±0');
	});
});

describe('formatScoreLine', () => {
	it('joins the scores with en dashes', () => {
		expect(formatScoreLine([11, 7])).toBe('11 – 7');
		expect(formatScoreLine([3, 2, 1])).toBe('3 – 2 – 1');
	});
});

describe('formatTeamSizes', () => {
	it.each([
		[[1, 1], '1 v 1'],
		[[2, 2], '2 v 2'],
		[[1, 1, 1], '1 v 1 v 1'],
		[[1, 2], '1 v 2']
	])('%j is %s', (sizes, text) => {
		expect(formatTeamSizes(sizes)).toBe(text);
	});
});

describe('formatRank', () => {
	it('gives the rank out of the ranked players', () => {
		expect(formatRank(3, 12)).toBe('#3 of 12');
	});
});

describe('formatDate', () => {
	it('names the date and the time', () => {
		const text = formatDate('2026-03-14T15:09:00Z', 'en-GB', 'UTC');
		expect(text).toContain('14 Mar 2026');
		expect(text).toContain('15:09');
	});
});

describe('formatRelative', () => {
	const now = Date.parse('2026-03-14T12:00:00Z');
	const ago = (seconds: number) => new Date(now - seconds * 1000).toISOString();
	// The exact words come from the runtime's CLDR data, so compare with Intl's own text
	const intl = new Intl.RelativeTimeFormat('en-US', { numeric: 'auto', style: 'short' });

	it.each<[number, number, Intl.RelativeTimeFormatUnit]>([
		[0, 0, 'second'],
		[59, 0, 'second'],
		[60, -1, 'minute'],
		[3 * 60 + 59, -3, 'minute'],
		[59 * 60, -59, 'minute'],
		[3600, -1, 'hour'],
		[23 * 3600, -23, 'hour'],
		[24 * 3600, -1, 'day'],
		[3 * 86400, -3, 'day'],
		[7 * 86400, -1, 'week'],
		[29 * 86400, -4, 'week'],
		[30 * 86400, -1, 'month'],
		[364 * 86400, -12, 'month'],
		[365 * 86400, -1, 'year'],
		[800 * 86400, -2, 'year']
	])('%d s ago counts %d %s', (seconds, count, unit) => {
		expect(formatRelative(ago(seconds), now, 'en-US')).toBe(intl.format(count, unit));
	});

	it('says "now" and "yesterday" rather than counting', () => {
		expect(formatRelative(ago(0), now, 'en-US')).toBe('now');
		expect(formatRelative(ago(86400), now, 'en-US')).toBe('yesterday');
	});

	it('treats a slightly fast server clock as now', () => {
		expect(formatRelative(ago(-30), now, 'en-US')).toBe('now');
	});
});

describe('SETTLE_MATCHES', () => {
	it('is a positive whole number', () => {
		expect(Number.isInteger(SETTLE_MATCHES) && SETTLE_MATCHES > 0).toBe(true);
	});
});
