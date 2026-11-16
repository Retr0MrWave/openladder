import { flushSync } from 'svelte';
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import { goto, invalidate } from '$app/navigation';
import type { MatchOut, UserOut } from '#lib/api/client.ts';
import { QueueStore } from '#lib/stores/queue.svelte.ts';
import {
	deferred,
	mockApi,
	networkError,
	ok,
	problem,
	type MockResponse
} from '#lib/testing/api.ts';
import { resetAppState } from '#lib/testing/app-state.svelte.ts';
import { aMatch, alice, aStatus, aUser, bob, carol, dave } from '#lib/testing/fixtures.ts';
import { advance, fakeEnv, fakeSource, flush } from '#lib/testing/live.ts';
import { announcements } from '#lib/ui/announce.svelte.ts';
import { toasts } from '#lib/ui/toast.svelte.ts';
import MatchRoomView from './MatchRoomView.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

const MATCH = '/api/v1/matches/{match_id}';
const SCORES = '/api/v1/matches/{match_id}/scores';
const CONFIRM = '/api/v1/matches/{match_id}/scores/confirm';
const REJECT = '/api/v1/matches/{match_id}/scores/reject';
const RENAME = '/api/v1/matches/{match_id}/team-name';
const TICKET = '/api/v1/matchmaking/ticket';

/** alice (me) against bob. */
const open = aMatch({ id: 4 });
const reported = aMatch({ id: 4, scores: [11, 7], confirmed: ['bob'] });
const waiting = aMatch({ id: 4, scores: [11, 7], confirmed: ['alice'] });
const finished = aMatch({ id: 4, scores: [11, 7], confirmed: ['alice', 'bob'] });

type Reply =
	MockResponse<MatchOut> | (() => MockResponse<MatchOut> | Promise<MockResponse<MatchOut>>);

const button = (name: string) => page.getByRole('button', { name, exact: true });
const textbox = (name: string) => page.getByRole('textbox', { name, exact: true });
const heading = (name: string) => page.getByRole('heading', { name, exact: true });
const team = (name: string) => page.getByRole('group', { name, exact: true });
const polite = () => announcements.polite.map(({ text }) => text);

const named = (match: MatchOut, index: number, name: string): MatchOut => ({
	...match,
	teams: match.teams.map((t) => (t.index === index ? { ...t, name } : t))
});

/**
 * The room for `initial` on a fake server whose polls answer `polls`. The page starts hidden, so
 * the room polls only when a test calls `pollNow()`.
 */
async function mount(
	initial: MatchOut,
	{
		user = alice,
		polls = ok(initial),
		offline
	}: { user?: UserOut; polls?: Reply; offline?: boolean } = {}
) {
	const server = mockApi();
	const answer = (reply: Reply) =>
		server.on('get', MATCH, typeof reply === 'function' ? reply : () => reply);
	answer(polls);
	const env = fakeEnv();
	env.hide();
	const queue = new QueueStore({ env: fakeEnv(), live: fakeSource() });
	onTestFinished(() => queue.reset());
	const acknowledge = vi.spyOn(queue, 'acknowledge');
	const screen = await render(MatchRoomView, {
		initial,
		user,
		env,
		live: fakeSource(),
		queue,
		offline
	});
	return {
		server,
		answer,
		queue,
		acknowledge,
		screen,
		/** One poll, now, and its answer applied. */
		async pollNow() {
			env.focus();
			await flush();
		}
	};
}

afterEach(() => {
	announcements.clear();
	toasts.clear();
	resetAppState();
	vi.clearAllMocks();
	vi.useRealTimers();
});

describe('the room', () => {
	it('names the match and what it needs, and acknowledges it', async () => {
		const { acknowledge } = await mount(reported);
		await expect
			.element(page.getByRole('heading', { level: 1 }))
			.toHaveTextContent('Tennis · Singles');
		await expect.element(page.getByText('Confirm result')).toBeVisible();
		expect(document.title).toBe('Confirm result · Tennis · OpenLadder');
		expect(acknowledge).toHaveBeenCalledWith(4);
	});

	it('shows two teams in index order, with mine marked', async () => {
		await mount(aMatch({ teams: [[alice], [bob]], me: 'bob' }), { user: bob });
		const names = page
			.getByRole('group')
			.elements()
			.map((el) => el.getAttribute('aria-label'));
		expect(names).toEqual(['Team 1', 'Team 2']);
		await expect.element(team('Team 2').getByText('Your team')).toBeVisible();
		await expect.element(team('Team 2').getByText('(you)')).toBeVisible();
		await expect.element(team('Team 1').getByText('Your team')).not.toBeInTheDocument();
		await expect.element(page.getByText('vs', { exact: true })).toBeVisible();
	});

	it.each([
		['three teams', [[alice], [bob], [carol]]],
		['uneven teams', [[alice], [bob, carol]]]
	])('shows %s in index order', async (_, teams) => {
		await mount(aMatch({ teams, me: 'bob' }), { user: bob });
		const names = page
			.getByRole('group')
			.elements()
			.map((el) => el.getAttribute('aria-label'));
		expect(names).toEqual(teams.map((_, i) => `Team ${i + 1}`));
		await expect.element(team('Team 2').getByText('Your team')).toBeVisible();
		await expect.element(team('Team 2').getByText('bob')).toBeVisible();
	});

	it('shows a team name as text, never as markup', async () => {
		const name = '<img src=x onerror=alert(1)>';
		await mount(named(open, 1, name));
		await expect.element(team(name).getByRole('heading')).toBeVisible();
		expect(team(name).getByRole('heading').element().textContent).toBe(name);
		expect(document.querySelector('img')).toBeNull();
	});

	it('keeps an old-site partial score off the card, and in the form', async () => {
		await mount(aMatch({ id: 4, scores: [11, null] }));
		expect(team('Team 1').element().textContent).not.toContain('11');
		await expect.element(textbox('Team 1 score')).toHaveValue('11');
		await expect.element(textbox('Team 2 score')).toHaveValue('');
		await expect
			.element(page.getByText('Partly reported from the old site. Check both scores.'))
			.toBeVisible();
	});

	it('shows who has confirmed while it waits', async () => {
		await mount(
			aMatch({
				teams: [
					[alice, carol],
					[bob, dave]
				],
				scores: [11, 7],
				confirmed: ['bob', 'alice']
			})
		);
		await expect.element(team('Team 2').getByText('Confirmed')).toBeVisible();
		await expect.element(team('Team 1').getByText('Waiting')).toBeVisible();
		await expect.element(page.getByText('Waiting for: carol, dave')).toBeVisible();
		await expect.element(button('Reject')).toBeVisible();
	});

	it('announces what others did, once', async () => {
		const { answer, pollNow } = await mount(open);
		answer(ok(reported));
		await pollNow();
		await pollNow();
		expect(polite()).toEqual(['bob reported 11 – 7. Please confirm.']);
		await expect.element(heading('Is this result right?')).toBeVisible();
	});

	it('says reconnecting after two failed polls', async () => {
		const { answer, pollNow } = await mount(open);
		answer(networkError());
		await pollNow();
		await expect.element(page.getByText('Reconnecting…')).not.toBeInTheDocument();
		await pollNow();
		await expect.element(page.getByText('Reconnecting…')).toBeVisible();
	});

	it('shows the not-found page when the match disappears', async () => {
		const { answer, pollNow } = await mount(reported);
		button('Confirm 11 – 7').element().focus();
		answer(problem(404, 'not_found'));
		await pollNow();
		const title = page.getByRole('heading', { level: 1 });
		await expect.element(title).toHaveTextContent("We couldn't find that match");
		await expect.element(title).toHaveFocus();
		expect(document.title).toBe("We couldn't find that match · OpenLadder");
	});

	it('says the buttons wait while offline', async () => {
		const { server } = await mount(reported, { offline: true });
		await button('Confirm 11 – 7').click({ force: true }); // aria-disabled: Playwright waits otherwise
		await expect.element(button('Confirm 11 – 7')).toHaveAttribute('aria-disabled', 'true');
		await expect.element(page.getByText("You're offline").first()).toBeVisible();
		expect(server.calls('post', CONFIRM)).toHaveLength(0);
	});
});

describe('polling, mounted', () => {
	it('polls 5 times in 10 s, without a request storm', async () => {
		vi.useFakeTimers();
		const server = mockApi();
		server.on('get', MATCH, () => ok(open));
		const queue = new QueueStore({ env: fakeEnv(), live: fakeSource() });
		render(MatchRoomView, {
			initial: open,
			user: alice,
			env: fakeEnv(),
			live: fakeSource(),
			queue
		});
		flushSync();
		await advance(10_000);
		expect(server.calls('get', MATCH)).toHaveLength(5);
	});

	it('never polls a finished match', async () => {
		vi.useFakeTimers();
		const server = mockApi();
		const queue = new QueueStore({ env: fakeEnv(), live: fakeSource() });
		render(MatchRoomView, {
			initial: finished,
			user: alice,
			env: fakeEnv(),
			live: fakeSource(),
			queue
		});
		flushSync();
		await advance(10_000);
		expect(server.calls()).toHaveLength(0);
	});
});

describe('reporting', () => {
	it('checks the scores before sending anything', async () => {
		const { server } = await mount(open);
		await button('Report result').click();
		await expect.element(team('Team 1').getByText('Enter a score.')).not.toBeInTheDocument();
		await expect.element(page.getByText('Enter a score.').first()).toBeVisible();
		expect(page.getByText('Enter a score.').elements()).toHaveLength(2);
		await expect.element(textbox('Team 1 score')).toHaveFocus();

		await textbox('Team 1 score').fill('-1');
		await textbox('Team 2 score').fill('1.5');
		await button('Report result').click();
		expect(page.getByText('Enter a whole number, 0 or more.').elements()).toHaveLength(2);
		await expect.element(textbox('Team 1 score')).toHaveAttribute('aria-invalid', 'true');

		await textbox('Team 1 score').fill('3000000000');
		await textbox('Team 2 score').fill('7');
		await button('Report result').click();
		await expect.element(page.getByText('Enter a number up to 2147483647.')).toBeVisible();
		expect(server.calls('post', SCORES)).toHaveLength(0);
	});

	it('names the result on its button once both scores are in', async () => {
		await mount(open);
		await textbox('Team 1 score').fill('11');
		await expect.element(button('Report result')).toBeVisible();
		await textbox('Team 2 score').fill('7');
		await expect.element(button('Report 11 – 7')).toBeVisible();
	});

	it('sends every team once, as integers, and moves on to the waiting panel', async () => {
		const { server } = await mount(open);
		server.on('post', SCORES, () => ok(waiting));
		await textbox('Team 1 score').fill(' 11 ');
		await textbox('Team 2 score').fill('7');
		await button('Report 11 – 7').click();

		await expect.element(heading('Waiting for confirmation')).toHaveFocus();
		expect(server.calls('post', SCORES)[0].body).toEqual({
			scores: [
				{ team_index: 0, score: 11 },
				{ team_index: 1, score: 7 }
			]
		});
		await expect.element(page.getByText('Waiting for: bob')).toBeVisible();
	});

	it('sends one report for a double tap', async () => {
		const { server } = await mount(open);
		const answer = deferred<MatchOut>();
		server.on('post', SCORES, answer.handler);
		await textbox('Team 1 score').fill('11');
		await textbox('Team 2 score').fill('7');
		// The label turns into "Reporting…", so the second tap goes to the same element
		const report = button('Report 11 – 7').element() as HTMLButtonElement;
		await button('Report 11 – 7').click();
		await expect.element(page.getByRole('button', { name: 'Reporting…' })).toBeVisible();
		report.click();
		await flush();
		answer.resolve(ok(waiting));
		await expect.element(heading('Waiting for confirmation')).toBeVisible();
		expect(server.calls('post', SCORES)).toHaveLength(1);
	});

	it('steps scores up and down, never below 0', async () => {
		await mount(open);
		await page.getByRole('button', { name: 'Increase Team 1 score' }).click();
		await page.getByRole('button', { name: 'Increase Team 1 score' }).click();
		await page.getByRole('button', { name: 'Decrease Team 2 score' }).click();
		await expect.element(textbox('Team 1 score')).toHaveValue('2');
		await expect.element(textbox('Team 2 score')).toHaveValue('0');
	});

	it('moves to the next score on Enter', async () => {
		const { server } = await mount(open);
		await textbox('Team 1 score').fill('11');
		await userEvent.keyboard('{Enter}');
		await expect.element(textbox('Team 2 score')).toHaveFocus();
		await expect.element(textbox('Team 1 score')).toHaveAttribute('enterkeyhint', 'next');
		await expect.element(textbox('Team 2 score')).toHaveAttribute('enterkeyhint', 'done');
		expect(server.calls('post', SCORES)).toHaveLength(0);
	});

	it('says nothing when the stored report is mine, and its answer was lost', async () => {
		const { server, answer } = await mount(open);
		server.on('post', SCORES, () => problem(409, 'scores_already_reported'));
		answer(ok(waiting));
		await textbox('Team 1 score').fill('11');
		await textbox('Team 2 score').fill('7');
		await button('Report 11 – 7').click();

		await expect.element(heading('Waiting for confirmation')).toHaveFocus();
		await expect.element(page.getByRole('status')).not.toBeInTheDocument();
	});

	it('quotes both results when someone else reported first', async () => {
		const { server, answer } = await mount(open);
		server.on('post', SCORES, () => problem(409, 'scores_already_reported'));
		answer(ok(reported));
		await textbox('Team 1 score').fill('11');
		await textbox('Team 2 score').fill('6');
		await button('Report 11 – 6').click();

		await expect.element(heading('Is this result right?')).toHaveFocus();
		await expect
			.element(page.getByRole('status'))
			.toHaveTextContent('bob already reported 11 – 7. You entered 11 – 6. Check it below.');
	});

	it('keeps the draft after a network failure', async () => {
		const { server } = await mount(open);
		server.on('post', SCORES, () => networkError());
		await textbox('Team 1 score').fill('11');
		await textbox('Team 2 score').fill('7');
		await button('Report 11 – 7').click();

		await expect
			.element(page.getByRole('alert'))
			.toHaveTextContent("Couldn't report the result. Try again.");
		await expect.element(textbox('Team 1 score')).toHaveValue('11');
		await expect.element(button('Report 11 – 7')).not.toHaveAttribute('aria-disabled');
	});
});

describe('the draft', () => {
	it('survives polls that bring nothing new', async () => {
		const { pollNow } = await mount(open);
		await textbox('Team 1 score').fill('11');
		await textbox('Team 2 score').fill('6');
		await pollNow();
		await pollNow();
		await pollNow();
		await expect.element(textbox('Team 1 score')).toHaveValue('11');
		await expect.element(textbox('Team 2 score')).toHaveValue('6');
	});

	it('is quoted when a report overtakes it, and confirm sends what is shown', async () => {
		const { server, answer, pollNow } = await mount(open);
		server.on('post', CONFIRM, () => ok(finished));
		await textbox('Team 1 score').fill('11');
		await textbox('Team 2 score').fill('6');
		answer(ok(reported));
		await pollNow();

		await expect
			.element(page.getByRole('status'))
			.toHaveTextContent(
				'bob reported 11 – 7 while you were entering a result. You entered 11 – 6.'
			);
		expect(polite()).toEqual([
			'bob reported 11 – 7 while you were entering a result. You entered 11 – 6.'
		]);
		await expect.element(heading('Is this result right?')).toHaveFocus();
		await button('Confirm 11 – 7').click();
		await expect.element(heading('Final result')).toBeVisible();
		expect(server.calls('post', CONFIRM)[0].body).toEqual({
			scores: [
				{ team_index: 0, score: 11 },
				{ team_index: 1, score: 7 }
			]
		});
	});
});

describe('confirming', () => {
	it('explains a changed result, and asks again', async () => {
		const changed = aMatch({ id: 4, scores: [7, 11], confirmed: ['bob'] });
		const { server } = await mount(reported, { polls: ok(changed) });
		server.on('post', CONFIRM, () => problem(409, 'scores_changed'));
		await button('Confirm 11 – 7').click();

		await expect
			.element(page.getByRole('status'))
			.toHaveTextContent('The result changed to 7 – 11. Check it again before you confirm.');
		expect(polite()).toEqual([
			'The result changed to 7 – 11. Check it again before you confirm.'
		]);
		await expect.element(heading('Is this result right?')).toHaveFocus();
		await expect.element(button('Confirm 7 – 11')).not.toHaveAttribute('aria-disabled');
		expect(server.calls('post', CONFIRM)).toHaveLength(1);
	});

	it('asks for a new report when the result was withdrawn', async () => {
		const { server } = await mount(reported, { polls: ok(open) });
		server.on('post', CONFIRM, () => problem(409, 'scores_not_reported'));
		await button('Confirm 11 – 7').click();

		await expect.element(heading('Report the result')).toHaveFocus();
		await expect
			.element(page.getByRole('status'))
			.toHaveTextContent('The result was withdrawn. Report the score again.');
		await expect.element(textbox('Team 1 score')).toHaveValue('');
	});

	it('shows the final result when the match finished meanwhile', async () => {
		const other = aMatch({ id: 4, scores: [11, 9], confirmed: ['alice', 'bob'] });
		const { server } = await mount(reported, { polls: ok(other) });
		server.on('post', CONFIRM, () => problem(409, 'match_concluded'));
		await button('Confirm 11 – 7').click();

		await expect.element(heading('Final result')).toHaveFocus();
		await expect
			.element(page.getByRole('status'))
			.toHaveTextContent('This match already finished with 11 – 9.');
		expect(invalidate).toHaveBeenCalledWith('app:data');
	});

	it('finishes the match with each rating change', async () => {
		const legacy = structuredClone(finished);
		legacy.teams[1].players[0] = {
			...legacy.teams[1].players[0],
			rating_after: null,
			provisional: null,
			rating_delta: null
		};
		const { server } = await mount(reported);
		server.on('post', CONFIRM, () => ok(legacy));
		await button('Confirm 11 – 7').click();

		await expect.element(heading('Final result')).toHaveFocus();
		const table = page.getByRole('table', { name: 'Rating changes' });
		const mine = table.getByRole('row', { name: /alice/ });
		await expect.element(mine).toHaveAttribute('aria-current', 'true');
		await expect.element(mine).toHaveTextContent('1512');
		await expect.element(mine.getByText('+12 ▲')).toBeVisible();
		await expect.element(table.getByRole('row', { name: /bob/ })).toHaveTextContent('—');
		expect(polite()).toEqual(['Match finished. Your rating is 1512, up 12.']);
		expect(document.title).toBe('Finished · Tennis · OpenLadder');
		expect(invalidate).toHaveBeenCalledWith('app:data');
	});

	it('marks provisional ratings, and explains a rise', async () => {
		const settling = structuredClone(finished);
		settling.teams[0].players[0].provisional = true;
		await mount(settling);
		const table = page.getByRole('table', { name: 'Rating changes' });
		await expect
			.element(table.getByRole('row', { name: /alice/ }).getByText('Provisional'))
			.toBeVisible();
		await expect
			.element(table.getByRole('row', { name: /bob/ }).getByText('Provisional'))
			.not.toBeInTheDocument();
		await expect
			.element(
				page.getByText(
					'New ratings settle over your first 10 matches, so they can rise even after a loss.'
				)
			)
			.toBeVisible();
	});

	it('shows an inline error when the server is unreachable', async () => {
		const { server } = await mount(reported);
		server.on('post', CONFIRM, () => networkError());
		await button('Confirm 11 – 7').click();
		await expect
			.element(page.getByRole('alert'))
			.toHaveTextContent("Couldn't confirm the result. Try again.");
		await expect.element(button('Confirm 11 – 7')).not.toHaveAttribute('aria-disabled');
	});
});

describe('rejecting', () => {
	it('asks first, and Cancel sends nothing', async () => {
		const { server } = await mount(reported);
		server.on('post', REJECT, () => ok(open));
		await button('Reject').click();
		const dialog = page.getByRole('dialog', { name: 'Reject 11 – 7?' });
		await expect.element(dialog).toBeVisible();
		await expect
			.element(dialog)
			.toHaveTextContent('The score is cleared for everyone and someone reports it again.');

		await dialog.getByRole('button', { name: 'Cancel' }).click();
		await expect.element(dialog).not.toBeInTheDocument();
		await expect.element(button('Reject')).toHaveFocus();
		expect(server.calls('post', REJECT)).toHaveLength(0);
	});

	it('reopens the form with the rejected scores, ready to fix', async () => {
		const { server } = await mount(reported);
		server.on('post', REJECT, () => ok(open));
		await button('Reject').click();
		await button('Reject result').click();

		await expect.element(textbox('Team 1 score')).toHaveFocus();
		await expect.element(textbox('Team 1 score')).toHaveValue('11');
		await expect.element(textbox('Team 2 score')).toHaveValue('7');
		await expect
			.element(page.getByRole('status'))
			.toHaveTextContent('Result rejected. Enter the correct score.');
		expect(server.calls('post', REJECT)[0].body).toEqual({
			scores: [
				{ team_index: 0, score: 11 },
				{ team_index: 1, score: 7 }
			]
		});
	});

	it('explains a result that changed while the dialog was open', async () => {
		const changed = aMatch({ id: 4, scores: [7, 11], confirmed: ['bob'] });
		const { server, answer, pollNow } = await mount(reported);
		server.on('post', REJECT, () => problem(409, 'scores_changed'));
		await button('Reject').click();
		answer(ok(changed));
		await pollNow();
		await button('Reject result').click();

		await expect
			.element(page.getByRole('status'))
			.toHaveTextContent('The result changed to 7 – 11. Check it again before you confirm.');
		await expect.element(heading('Is this result right?')).toHaveFocus();
		expect(server.calls('post', REJECT)[0].body).toEqual({
			scores: [
				{ team_index: 0, score: 11 },
				{ team_index: 1, score: 7 }
			]
		});
		for (const name of ['Team 1', 'Team 2']) {
			const score = team(name).getByText('Score').element().parentElement;
			expect(score?.classList).toContain('motion-safe:animate-highlight');
		}
	});

	it('says nothing when the result was already gone', async () => {
		const { server } = await mount(reported, { polls: ok(open) });
		server.on('post', REJECT, () => problem(409, 'scores_not_reported'));
		await button('Reject').click();
		await button('Reject result').click();

		await expect.element(heading('Report the result')).toHaveFocus();
		await expect.element(page.getByRole('status')).not.toBeInTheDocument();
	});

	it('withdraws my own report', async () => {
		const { server } = await mount(waiting);
		server.on('post', REJECT, () => ok(open));
		await button('Withdraw result').click();
		const dialog = page.getByRole('dialog', { name: 'Withdraw 11 – 7?' });
		await expect.element(dialog).toBeVisible();
		await dialog.getByRole('button', { name: 'Withdraw result' }).click();

		await expect
			.element(page.getByRole('status'))
			.toHaveTextContent('Result withdrawn. Enter the correct score.');
		await expect.element(textbox('Team 1 score')).toHaveValue('11');
	});
});

describe('renaming my team', () => {
	it('offers the control on my team only, while the match is open', async () => {
		await mount(open);
		await expect
			.element(team('Team 1').getByRole('button', { name: 'Rename your team' }))
			.toBeVisible();
		expect(page.getByRole('button', { name: 'Rename your team' }).elements()).toHaveLength(1);
	});

	it('has no control once the match is over', async () => {
		await mount(finished);
		await expect.element(heading('Final result')).toBeVisible();
		await expect
			.element(page.getByRole('button', { name: 'Rename your team' }))
			.not.toBeInTheDocument();
	});

	it('saves on Enter, and returns focus to the pencil', async () => {
		const { server } = await mount(open);
		server.on('put', RENAME, ({ body }) => ok(named(open, 0, body.name)));
		await button('Rename your team').click();
		await expect.element(textbox('Team name')).toHaveFocus();
		await expect.element(textbox('Team name')).toHaveValue('Team 1');

		await textbox('Team name').fill('  Aces ');
		await userEvent.keyboard('{Enter}');
		await expect.element(team('Aces').getByRole('heading', { name: 'Aces' })).toBeVisible();
		await expect.element(button('Rename your team')).toHaveFocus();
		expect(server.calls('put', RENAME)[0].body).toEqual({ name: 'Aces' });
		expect(toasts.items.map(({ message }) => message)).toEqual(['Team renamed']);
	});

	it('cancels on Escape', async () => {
		const { server } = await mount(open);
		await button('Rename your team').click();
		await textbox('Team name').fill('Aces');
		await userEvent.keyboard('{Escape}');
		await expect.element(button('Rename your team')).toHaveFocus();
		await expect.element(heading('Team 1')).toBeVisible();
		expect(server.calls('put', RENAME)).toHaveLength(0);
	});

	it('asks for a name, and closes for an unchanged one without asking the server', async () => {
		const { server } = await mount(open);
		await button('Rename your team').click();
		await textbox('Team name').fill('   ');
		await button('Save').click();
		await expect.element(page.getByText('Enter a team name')).toBeVisible();
		await expect.element(textbox('Team name')).toHaveFocus();

		await textbox('Team name').fill('Team 1 ');
		await button('Save').click();
		await expect.element(button('Rename your team')).toHaveFocus();
		expect(server.calls('put', RENAME)).toHaveLength(0);
	});

	it('closes when the match has finished meanwhile', async () => {
		const { server } = await mount(reported, { polls: ok(finished) });
		server.on('put', RENAME, () => problem(409, 'match_concluded'));
		await button('Rename your team').click();
		await textbox('Team name').fill('Aces');
		await button('Save').click();

		await expect
			.element(page.getByRole('status'))
			.toHaveTextContent("The match has finished. Names can't change any more.");
		await expect.element(textbox('Team name')).not.toBeInTheDocument();
		await expect.element(heading('Final result')).toHaveFocus();
	});

	it('moves focus to the final result when a poll ends the match while I type', async () => {
		const { answer, pollNow } = await mount(waiting);
		await button('Rename your team').click();
		await textbox('Team name').fill('Aces');
		answer(ok(finished));
		await pollNow();

		await expect.element(textbox('Team name')).not.toBeInTheDocument();
		await expect.element(heading('Final result')).toHaveFocus();
	});

	it('keeps my typing when the team is renamed elsewhere, and says so', async () => {
		const { answer, pollNow } = await mount(open);
		await button('Rename your team').click();
		await textbox('Team name').fill('Aces');
		answer(ok(named(open, 0, 'Smashers')));
		await pollNow();

		await expect.element(textbox('Team name')).toHaveValue('Aces');
		await expect
			.element(page.getByText("Your team was renamed to 'Smashers' meanwhile."))
			.toBeVisible();
		expect(polite()).toEqual(["Your team was renamed to 'Smashers'."]);
	});

	it('shows an error under the name from the server', async () => {
		const { server } = await mount(open);
		server.on('put', RENAME, () =>
			problem(422, 'validation_error', {
				errors: [{ loc: ['body', 'payload', 'name'], msg: 'Too long', type: 'too_long' }]
			})
		);
		await button('Rename your team').click();
		await textbox('Team name').fill('Aces');
		await button('Save').click();
		await expect.element(page.getByText('Too long')).toBeVisible();
		await expect.element(textbox('Team name')).toHaveValue('Aces');
	});
});

describe('after the match', () => {
	it('plays again in the same queue, then goes home', async () => {
		const { server } = await mount(finished);
		server.on('put', TICKET, () => ok(aStatus('searching')));
		await button('Play again').click();

		await vi.waitFor(() => expect(goto).toHaveBeenCalledWith('/'));
		expect(server.calls('put', TICKET)[0].body).toEqual({ queue_id: 1 });
	});

	it('links to the game and its stats', async () => {
		await mount(finished);
		await expect
			.element(page.getByRole('link', { name: 'Find another match' }))
			.toHaveAttribute('href', '/play/1');
		await expect
			.element(page.getByRole('link', { name: 'See stats' }))
			.toHaveAttribute('href', '/stats/1');
	});

	it('says when it could not start searching', async () => {
		const { server } = await mount(finished);
		server.on('put', TICKET, () => networkError());
		await button('Play again').click();
		await expect
			.element(page.getByRole('alert'))
			.toHaveTextContent("Couldn't start searching. Try again.");
		expect(goto).not.toHaveBeenCalled();
	});
});

describe('the action panel on a phone', () => {
	/** A 390 × 664 phone (Safari with its toolbar), with the shell's header and a 90 px bottom bar. */
	async function phone() {
		const { innerWidth: width, innerHeight: height } = window;
		await page.viewport(390, 664);
		const { body, documentElement: html } = document;
		body.style.paddingTop = '80px';
		body.style.paddingBottom = 'calc(90px + 2rem)';
		html.style.setProperty('--ol-fixed-bottom', '90px');
		const bar = document.createElement('div');
		bar.style.cssText = 'position: fixed; inset: auto 0 0; height: 90px; z-index: 40';
		body.append(bar);
		onTestFinished(async () => {
			bar.remove();
			body.style.padding = '';
			html.style.removeProperty('--ol-fixed-bottom');
			await page.viewport(width, height);
		});
	}

	const panel = (name: string) => heading(name).element().closest('section')!;
	const position = (el: Element) => getComputedStyle(el).position;
	/** Whether `el`'s middle shows on screen, rather than something drawn over it. */
	function shown(el: Element): boolean {
		const { left, top, width, height } = el.getBoundingClientRect();
		const hit = document.elementFromPoint(left + width / 2, top + height / 2);
		return hit !== null && el.contains(hit);
	}

	it('sticks above the bars, but never over the focused rename control', async () => {
		await phone();
		await mount(aMatch({ id: 4, scores: [11, 7], confirmed: ['alice'], me: 'bob' }), {
			user: bob
		});
		const confirm = panel('Is this result right?');
		expect(position(confirm)).toBe('sticky');
		expect(Math.round(confirm.getBoundingClientRect().bottom)).toBe(664 - 90);

		await userEvent.tab();
		await expect.element(button('Rename your team')).toHaveFocus();
		expect(shown(button('Rename your team').element())).toBe(true);
		expect(position(confirm)).toBe('static');

		await userEvent.keyboard('{Enter}');
		await expect.element(textbox('Team name')).toHaveFocus();
		expect(shown(textbox('Team name').element())).toBe(true);
		expect(shown(button('Save').element())).toBe(true);

		button('Confirm 11 – 7').element().focus();
		expect(position(confirm)).toBe('sticky');
	});

	it('scrolls with the page when it would cover most of the screen', async () => {
		await phone();
		await mount(aMatch({ id: 4, teams: [[alice], [bob], [carol]], me: 'bob' }), {
			user: bob
		});
		expect(position(panel('Report the result'))).toBe('static');
		expect(shown(page.getByRole('heading', { level: 1 }).element())).toBe(true);
		expect(shown(button('Rename your team').element())).toBe(true);
	});
});

describe('large text on a narrow phone', () => {
	it.each([
		['report', open],
		['confirm', reported],
		['waiting', waiting],
		['result', finished]
	])('keeps the %s panel within the screen', async (_, match) => {
		await page.viewport(320, 640);
		document.documentElement.style.fontSize = '200%';
		onTestFinished(() => void (document.documentElement.style.fontSize = ''));
		const long = aUser({ id: 9, username: 'an_extraordinarily_long_username' });
		const teams = [[alice], [long]];
		await mount(
			named(
				aMatch({
					id: 4,
					teams,
					scores: match.teams.map((t) => t.score),
					confirmed: match.teams
						.flatMap((t) => t.players)
						.filter((p) => p.score_confirmed)
						.map((p) => (p.user.id === bob.id ? long.username : p.user.username))
				}),
				1,
				'A team with a very long name indeed'
			)
		);
		// Visually hidden content (the table's column headers on phones) sits in a 1 px clip
		const clipped = (el: Element | null): boolean =>
			el !== null && (el.getBoundingClientRect().width <= 1 || clipped(el.parentElement));
		const wide = [...document.body.querySelectorAll('*')]
			.filter((el) => el.getBoundingClientRect().right > 321 && !clipped(el))
			.map(
				(el) =>
					`${el.tagName}.${el.className} ${Math.round(el.getBoundingClientRect().right)}`
			);
		expect(wide).toEqual([]);
		expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(320);
	});
});
