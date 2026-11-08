import { describe, expect, it } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import { formatDate, SETTLE_MATCHES } from '#lib/format.ts';
import GameIcon from './GameIcon.svelte';
import { ICON_IMAGES } from './icons';
import RankBadge from './RankBadge.svelte';
import RatingDelta from './RatingDelta.svelte';
import RatingValue from './RatingValue.svelte';
import RelativeTime from './RelativeTime.svelte';
import { parent } from './spec-helpers';
import Timer from './Timer.svelte';

describe('RatingValue', () => {
	it('shows the rating without a thousands separator', async () => {
		await render(RatingValue, { props: { value: 1532, provisional: false } });
		await expect.element(page.getByText('1532')).toBeVisible();
		await expect.element(page.getByText('Provisional')).not.toBeInTheDocument();
	});

	it('explains a provisional rating', async () => {
		await render(RatingValue, { props: { value: 1490, provisional: true } });
		const explanation = `This rating is still settling. It counts for rank after about ${SETTLE_MATCHES} matches.`;
		const badge = page.getByText('Provisional');
		await expect.element(badge).toBeVisible();
		await expect.element(badge).toHaveAttribute('title', explanation);
		await expect.element(badge).toHaveTextContent(explanation);
	});

	it('shows no badge when the source does not say', async () => {
		await render(RatingValue, { props: { value: 1490, provisional: null } });
		await expect.element(page.getByText('1490')).toBeVisible();
		await expect.element(page.getByText('Provisional')).not.toBeInTheDocument();
	});

	it('says so without a rating, whatever the flag', async () => {
		await render(RatingValue, { props: { value: null, provisional: true } });
		await expect.element(page.getByText('No rating yet')).toBeVisible();
		await expect.element(page.getByText('Provisional')).not.toBeInTheDocument();
	});

	it('uses tabular figures, and has a large size', async () => {
		await render(RatingValue, { props: { value: 1532, size: 'lg' } });
		const style = getComputedStyle(page.getByText('1532').element());
		expect(style.fontVariantNumeric).toBe('tabular-nums');
		expect(Number.parseFloat(style.fontSize)).toBeGreaterThanOrEqual(30);
	});
});

describe('RatingDelta', () => {
	const visible = () => document.querySelector('[aria-hidden="true"]')?.textContent?.trim();
	const spoken = () => document.querySelector('.sr-only')?.textContent;

	it('marks a gain with colour, a sign and an arrow', async () => {
		await render(RatingDelta, { props: { value: 12 } });
		expect(visible()).toMatch(/^\+12\s+▲$/);
		expect(spoken()).toBe('up 12');
		await expect.element(parent(page.getByText('up 12'))).toHaveClass('text-success');
	});

	it('marks a loss with a real minus sign', async () => {
		await render(RatingDelta, { props: { value: -8 } });
		expect(visible()).toMatch(/^−8\s+▼$/);
		expect(spoken()).toBe('down 8');
		await expect.element(parent(page.getByText('down 8'))).toHaveClass('text-danger');
	});

	it('shows no change in muted text', async () => {
		await render(RatingDelta, { props: { value: 0 } });
		expect(visible()).toBe('±0');
		expect(spoken()).toBe('no change');
		await expect.element(parent(page.getByText('no change'))).toHaveClass('text-ink-muted');
	});

	it('shows a dash for a legacy row', async () => {
		await render(RatingDelta, { props: { value: null } });
		expect(visible()).toBe('—');
		expect(spoken()).toBe('unknown');
	});
});

describe('RankBadge', () => {
	it.each([
		[1, 'gold', 'bg-medal-gold'],
		[2, 'silver', 'bg-medal-silver'],
		[3, 'bronze', 'bg-medal-bronze']
	])('puts rank %d on a %s medal', async (rank, medal, classes) => {
		await render(RankBadge, { props: { rank } });
		const badge = page.getByText(`#${rank}`);
		await expect.element(badge).toHaveClass(classes);
		await expect.element(badge).toHaveTextContent(medal);
	});

	it('shows other ranks plainly', async () => {
		await render(RankBadge, { props: { rank: 7 } });
		await expect.element(page.getByText('#7')).toHaveTextContent(/^#7$/);
	});

	it('says Provisional without a rank', async () => {
		await render(RankBadge, { props: { rank: null } });
		await expect.element(page.getByText('Provisional')).toBeVisible();
	});
});

describe('GameIcon', () => {
	const tile = () => document.querySelector<HTMLElement>('[aria-hidden="true"]');

	it('draws a known key as a mask, so it takes the text colour', async () => {
		await render(GameIcon, { props: { icon: 'ping_pong', name: 'Ping pong' } });
		const mask = tile()?.querySelector('span');
		const style = getComputedStyle(mask as HTMLElement);
		expect(style.maskImage).toContain('url(');
		expect(style.getPropertyValue('--icon')).toContain(ICON_IMAGES.ping_pong);
		expect(style.backgroundColor).toBe(getComputedStyle(tile() as HTMLElement).color);
	});

	it('draws an inlined SVG too', async () => {
		await render(GameIcon, { props: { icon: 'person', name: 'Singles', kind: 'queue' } });
		const style = getComputedStyle(tile()?.querySelector('span') as HTMLElement);
		expect(style.maskImage).toContain('url(');
		expect(tile()?.querySelector('svg')).toBeNull();
	});

	it.each([null, 'tennis'])(
		'falls back to a letter tile for a game with key %s',
		async (icon) => {
			await render(GameIcon, { props: { icon, name: 'chess' } });
			expect(tile()?.textContent?.trim()).toBe('C');
		}
	);

	it.each([null, 'tennis'])(
		'falls back to a group icon for a queue with key %s',
		async (icon) => {
			await render(GameIcon, { props: { icon, name: 'Doubles', kind: 'queue' } });
			expect(tile()?.querySelector('svg')).not.toBeNull();
			expect(tile()?.textContent?.trim()).toBe('');
		}
	);

	it('is hidden from screen readers, since the name is next to it', async () => {
		await render(GameIcon, { props: { icon: null, name: 'Chess' } });
		expect(tile()).not.toBeNull();
	});
});

describe('Timer', () => {
	it('shows the time, and names it for screen readers', async () => {
		await render(Timer, { props: { seconds: 83 } });
		const timer = page.getByRole('timer', { name: 'Waiting time 1 minute 23 seconds' });
		await expect.element(timer).toHaveTextContent('1:23');
		expect(getComputedStyle(timer.element()).fontVariantNumeric).toBe('tabular-nums');
	});

	it('is never announced every second', async () => {
		await render(Timer, { props: { seconds: 83 } });
		const timer = page.getByRole('timer').element();
		expect(timer.getAttribute('aria-live') ?? 'off').toBe('off');
		expect(timer.closest('[aria-live]:not([aria-live="off"])')).toBeNull();
	});

	it('takes a label', async () => {
		await render(Timer, { props: { seconds: 5, label: 'Match time' } });
		await expect
			.element(page.getByRole('timer', { name: 'Match time 5 seconds' }))
			.toBeVisible();
	});
});

describe('RelativeTime', () => {
	it('is a time element with the absolute date on hover', async () => {
		const iso = new Date(Date.now() - 3 * 60_000).toISOString();
		await render(RelativeTime, { props: { iso } });
		const time = document.querySelector('time');
		expect(time?.dateTime).toBe(iso);
		expect(time?.title).toBe(formatDate(iso));
		expect(time?.textContent).toContain('3');
	});
});
