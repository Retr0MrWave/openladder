import { describe, expect, it } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import type { MatchStatus } from '#lib/api/client.ts';
import MatchStatusBadge from './MatchStatusBadge.svelte';

/** Badge's background for each tone used here. */
const BACKGROUND = { accent: 'bg-accent-soft', neutral: 'bg-surface-2' };

describe('MatchStatusBadge', () => {
	it.each<[MatchStatus, boolean | null, string, keyof typeof BACKGROUND]>([
		['awaiting_scores', null, 'Report score', 'accent'],
		['awaiting_scores', false, 'Report score', 'accent'],
		['awaiting_confirmation', true, 'Confirm result', 'accent'],
		['awaiting_confirmation', false, 'Waiting for others', 'neutral'],
		['awaiting_confirmation', null, 'Awaiting confirmation', 'neutral'],
		['concluded', null, 'Finished', 'neutral'],
		['concluded', false, 'Finished', 'neutral']
	])(
		'says what %s needs (mine to confirm: %s)',
		async (status, needsMyConfirmation, text, tone) => {
			await render(MatchStatusBadge, { status, needsMyConfirmation });
			const badge = page.getByText(text, { exact: true });
			await expect.element(badge).toBeVisible();
			// A call to action stands out; anything else stays quiet
			await expect.element(badge).toHaveClass(BACKGROUND[tone]);
		}
	);

	it("doesn't say whose turn it is when the source doesn't", async () => {
		await render(MatchStatusBadge, { status: 'awaiting_confirmation' });
		await expect.element(page.getByText('Awaiting confirmation')).toBeVisible();
	});
});
