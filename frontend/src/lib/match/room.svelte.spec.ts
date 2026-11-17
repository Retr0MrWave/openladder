import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { invalidate } from '$app/navigation';
import type { MatchOut } from '#lib/api/client.ts';
import {
	deferred,
	mockApi,
	networkError,
	ok,
	problem,
	sequence,
	serverError,
	type MockResponse
} from '#lib/testing/api.ts';
import { aMatch, alice } from '#lib/testing/fixtures.ts';
import { advance, fakeEnv, fakeSource, flush } from '#lib/testing/live.ts';
import { MatchRoom, type RoomCause } from './room.svelte.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));

const MATCH = '/api/v1/matches/{match_id}';
const SCORES = '/api/v1/matches/{match_id}/scores';
const CONFIRM = '/api/v1/matches/{match_id}/scores/confirm';
const REJECT = '/api/v1/matches/{match_id}/scores/reject';
const RENAME = '/api/v1/matches/{match_id}/team-name';

const open = aMatch({ id: 4 });
const reported = aMatch({ id: 4, scores: [11, 7], confirmed: ['bob'] });
const waiting = aMatch({ id: 4, scores: [11, 7], confirmed: ['alice'] });
const finished = aMatch({ id: 4, scores: [11, 7], confirmed: ['alice', 'bob'] });

type Reply =
	MockResponse<MatchOut> | (() => MockResponse<MatchOut> | Promise<MockResponse<MatchOut>>);

const rooms: MatchRoom[] = [];

/** A room seeded with `initial`, whose server answers polls with `polls`. */
function setup(initial: MatchOut = open, polls: Reply = ok(initial)) {
	const server = mockApi();
	const env = fakeEnv();
	const live = fakeSource();
	const queue = { refresh: vi.fn() };
	const reply = (r: Reply) => (typeof r === 'function' ? r : () => r);
	server.on('get', MATCH, reply(polls));

	const room = new MatchRoom({ initial, me: alice.id, env, live, queue });
	const changes: [MatchOut, MatchOut, RoomCause][] = [];
	room.onChange((prev, next, cause) => changes.push([prev, next, cause]));
	rooms.push(room);

	return {
		server,
		env,
		live,
		queue,
		room,
		changes,
		polls: () => server.calls('get', MATCH).length,
		answer: (r: Reply) => server.on('get', MATCH, reply(r)),
		async start() {
			room.start();
			await flush();
		}
	};
}

beforeEach(() => {
	vi.useFakeTimers();
	vi.mocked(invalidate).mockClear();
});
afterEach(() => {
	for (const room of rooms.splice(0)) room.start()();
	vi.useRealTimers();
});

describe('polling', () => {
	it('waits a full interval after the seed, then polls every 2 s', async () => {
		const { start, polls, server } = setup();
		await start();
		expect(polls()).toBe(0);

		await advance(1900);
		expect(polls()).toBe(0);
		await advance(100);
		expect(polls()).toBe(1);
		expect(server.calls('get', MATCH)[0].path).toBe('/api/v1/matches/4');
		await advance(8000);
		expect(polls()).toBe(5);
	});

	it('applies a changed match and tells its listeners', async () => {
		const { start, room, changes, answer } = setup();
		await start();
		answer(ok(reported));
		await advance(2000);

		expect(room.match).toEqual(reported);
		expect(changes).toEqual([[open, reported, 'poll']]);
	});

	it('keeps the same match when a poll brings nothing new', async () => {
		const { start, room, changes } = setup();
		await start();
		await advance(6000);
		expect(room.match).toBe(open);
		expect(changes).toEqual([]);
	});

	it('stops at the conclusion, for good', async () => {
		const { start, polls, answer, env } = setup(reported);
		await start();
		answer(ok(finished));
		await advance(2000);
		expect(polls()).toBe(1);

		await advance(20_000);
		env.focus();
		await advance(2000);
		expect(polls()).toBe(1);
	});

	it('never polls a match that was already over', async () => {
		const { start, polls, env } = setup(finished);
		await start();
		await advance(10_000);
		env.show();
		await advance(10_000);
		expect(polls()).toBe(0);
	});

	it('parks while the tab is hidden, and polls at once when it shows', async () => {
		const { start, polls, env } = setup();
		await start();
		await advance(2000);
		env.hide();
		await advance(30_000);
		expect(polls()).toBe(1);

		env.show();
		await flush();
		expect(polls()).toBe(2);
		await advance(2000);
		expect(polls()).toBe(3);
	});

	it('parks while offline, and polls when back online', async () => {
		const { start, polls, env } = setup();
		await start();
		env.goOffline();
		await advance(2000);
		expect(polls()).toBe(1);
		await advance(30_000);
		expect(polls()).toBe(1);

		env.goOnline();
		await flush();
		expect(polls()).toBe(2);
	});

	it('says it is reconnecting after two failures, and backs off', async () => {
		const { start, room, polls, answer } = setup();
		await start();
		answer(networkError());
		await advance(2000);
		expect(room.connection).toBe('ok');
		await advance(2000);
		expect(room.connection).toBe('retrying');
		expect(polls()).toBe(2);
		await advance(3900);
		expect(polls()).toBe(2);
		await advance(100);
		expect(polls()).toBe(3);

		answer(ok(open));
		await advance(8000);
		expect(room.connection).toBe('ok');
	});

	it('marks the match gone on a 404, and stops', async () => {
		const { start, room, polls, answer, env } = setup();
		await start();
		answer(problem(404, 'not_found'));
		await advance(2000);
		expect(room.gone).toBe(true);

		env.focus();
		await advance(10_000);
		expect(polls()).toBe(1);
	});

	it('stops when stopped', async () => {
		const { room, polls, env } = setup();
		const stop = room.start();
		expect(room.start()).toBe(stop);
		stop();
		await advance(10_000);
		expect(polls()).toBe(0);
		expect(env.listeners).toBe(0);
	});
});

describe('with push', () => {
	it('polls every 30 s while connected, and pokes on its own match only', async () => {
		const { start, polls, live } = setup();
		await start();
		live.open();
		await flush();
		expect(polls()).toBe(1);

		await advance(29_000);
		expect(polls()).toBe(1);
		await advance(1000);
		expect(polls()).toBe(2);

		live.emit({ type: 'match.changed', match_id: 5 });
		await flush();
		expect(polls()).toBe(2);
		live.emit({ type: 'match.changed', match_id: 4 });
		await flush();
		expect(polls()).toBe(3);
	});

	it('goes back to polling every 2 s when push drops', async () => {
		const { start, polls, live } = setup();
		await start();
		live.open();
		await flush();
		live.close();
		await flush();
		expect(polls()).toBe(2);
		await advance(2000);
		expect(polls()).toBe(3);
	});
});

describe('the conclusion', () => {
	it('refreshes the queue status and the page data', async () => {
		const { start, queue, answer } = setup(reported);
		await start();
		answer(ok(finished));
		await advance(2000);

		expect(queue.refresh).toHaveBeenCalledOnce();
		expect(invalidate).toHaveBeenCalledWith('app:data');
	});

	it('refreshes them after the last confirmation too', async () => {
		const { start, server, room, queue } = setup(reported);
		server.on('post', CONFIRM, () => ok(finished));
		await start();
		await room.confirm();

		expect(room.match).toEqual(finished);
		expect(queue.refresh).toHaveBeenCalledOnce();
		expect(invalidate).toHaveBeenCalledOnce();
	});
});

describe('actions', () => {
	it('report every team at once and apply the answer', async () => {
		const { start, server, room, changes } = setup();
		server.on('post', SCORES, () => ok(waiting));
		await start();
		const scores = [
			{ team_index: 0, score: 11 },
			{ team_index: 1, score: 7 }
		];
		const result = await room.report(scores);

		expect(result).toEqual({ ok: true, data: waiting });
		expect(server.calls('post', SCORES)[0].body).toEqual({ scores });
		expect(room.match).toEqual(waiting);
		expect(changes.at(-1)?.[2]).toBe('report');
	});

	it.each([
		['confirm', CONFIRM],
		['reject', REJECT]
	] as const)('%s the result on screen', async (action, path) => {
		const { start, server, room } = setup(reported);
		server.on('post', path, () => ok(action === 'confirm' ? finished : open));
		await start();
		await room[action]();
		expect(server.calls('post', path)[0].body).toEqual({
			scores: [
				{ team_index: 0, score: 11 },
				{ team_index: 1, score: 7 }
			]
		});
	});

	it('confirm nothing while no result is on screen', async () => {
		const { start, server, room } = setup(open);
		server.on('post', CONFIRM, () => ok(finished));
		await start();
		const result = await room.confirm();
		expect(result.ok || result.problem.code).toBe('aborted');
		expect(server.calls('post', CONFIRM)).toHaveLength(0);
	});

	it('reject the result the player saw, when given', async () => {
		const { start, server, room } = setup(reported);
		server.on('post', REJECT, () => ok(open));
		await start();
		const seen = [
			{ team_index: 0, score: 9 },
			{ team_index: 1, score: 7 }
		];
		await room.reject(seen);
		expect(server.calls('post', REJECT)[0].body).toEqual({ scores: seen });
	});

	it('rename my team', async () => {
		const { start, server, room } = setup();
		const named = { ...open, teams: [{ ...open.teams[0], name: 'Aces' }, open.teams[1]] };
		server.on('put', RENAME, () => ok(named));
		await start();
		await room.rename('Aces');
		expect(server.calls('put', RENAME)[0].body).toEqual({ name: 'Aces' });
		expect(room.match.teams[0].name).toBe('Aces');
	});

	it('send one request for a double tap, and say busy meanwhile', async () => {
		const { start, server, room } = setup(reported);
		const answer = deferred<MatchOut>();
		server.on('post', CONFIRM, answer.handler);
		await start();
		const first = room.confirm();
		const second = await room.confirm();
		expect(room.busy).toBe('confirm');
		expect(second.ok).toBe(false);

		answer.resolve(ok(finished));
		await first;
		expect(server.calls('post', CONFIRM)).toHaveLength(1);
		expect(room.busy).toBeNull();
	});

	it('drop a poll that resolves during a confirm', async () => {
		const { start, server, room, answer } = setup(reported);
		const poll = deferred<MatchOut>();
		const confirm = deferred<MatchOut>();
		answer(poll.handler);
		server.on('post', CONFIRM, confirm.handler);
		await start();
		await advance(2000);

		const done = room.confirm();
		await flush();
		poll.resolve(ok(open));
		await flush();
		expect(room.match).toEqual(reported);

		confirm.resolve(ok(finished));
		await done;
		expect(room.match).toEqual(finished);
	});

	it('drop a poll that was sent during a report', async () => {
		const { start, server, room, answer } = setup();
		const report = deferred<MatchOut>();
		server.on('post', SCORES, report.handler);
		answer(ok(open));
		await start();
		const done = room.report([
			{ team_index: 0, score: 11 },
			{ team_index: 1, score: 7 }
		]);
		await advance(2000);
		report.resolve(ok(waiting));
		await done;
		await flush();
		expect(room.match).toEqual(waiting);
	});

	it('leave the match as it was after a network failure', async () => {
		const { start, server, room } = setup(reported);
		server.on('post', CONFIRM, () => networkError());
		await start();
		const result = await room.confirm();
		expect(result.ok || result.problem.code).toBe('network');
		expect(room.match).toEqual(reported);
		expect(room.notice).toBeNull();
		expect(server.calls('get', MATCH)).toHaveLength(0);
	});

	it('mark the match gone on a 404', async () => {
		const { start, server, room } = setup(reported);
		server.on('post', CONFIRM, () => problem(404, 'not_found'));
		await start();
		await room.confirm();
		expect(room.gone).toBe(true);
	});
});

describe('conflicts', () => {
	it('refetch first, then explain a changed result and highlight it', async () => {
		const changed = aMatch({ id: 4, scores: [7, 11], confirmed: ['bob'] });
		const { start, server, room, changes } = setup(reported, ok(changed));
		server.on('post', CONFIRM, () => problem(409, 'scores_changed'));
		await start();
		const result = await room.confirm();

		expect(result.ok || result.problem.code).toBe('scores_changed');
		expect(room.match).toEqual(changed);
		expect(changes.at(-1)?.[2]).toBe('refetch');
		expect(room.notice).toMatchObject({
			tone: 'warning',
			text: 'The result changed to 7 – 11. Check it again before you confirm.',
			highlight: [0, 1]
		});
		expect(server.calls('post', CONFIRM)).toHaveLength(1);
		expect(room.busy).toBeNull();
	});

	it('say nothing when my own lost report is the stored one', async () => {
		const { start, server, room } = setup(open, ok(waiting));
		server.on('post', SCORES, () => problem(409, 'scores_already_reported'));
		await start();
		await room.report([
			{ team_index: 0, score: 11 },
			{ team_index: 1, score: 7 }
		]);
		expect(room.match).toEqual(waiting);
		expect(room.notice).toBeNull();
	});

	it('quote both results when someone else reported first', async () => {
		const { start, server, room } = setup(open, ok(reported));
		server.on('post', SCORES, () => problem(409, 'scores_already_reported'));
		await start();
		await room.report([
			{ team_index: 0, score: 11 },
			{ team_index: 1, score: 6 }
		]);
		expect(room.notice?.text).toBe(
			'bob already reported 11 – 7. You entered 11 – 6. Check it below.'
		);
	});

	it('explain a finished match, with a new id for each notice', async () => {
		const { start, server, room } = setup(reported, ok(finished));
		server.on('post', REJECT, () => problem(409, 'match_concluded'));
		await start();
		await room.reject();
		const first = room.notice;
		expect(first?.text).toBe('This match already finished with 11 – 7.');

		await room.reject();
		expect(room.notice?.id).not.toBe(first?.id);
	});

	it('keep a notice through polls of the same state, and drop it when the state moves on', async () => {
		const changed = aMatch({ id: 4, scores: [7, 11], confirmed: ['bob'] });
		const { start, server, room, answer } = setup(reported, ok(changed));
		server.on('post', CONFIRM, () => problem(409, 'scores_changed'));
		await start();
		await room.confirm();
		await advance(4000);
		expect(room.notice).not.toBeNull();

		answer(ok(aMatch({ id: 4 })));
		await advance(2000);
		expect(room.notice).toBeNull();
	});

	it('clear the notice when the next action starts', async () => {
		const { start, server, room } = setup(reported, ok(finished));
		server.on('post', CONFIRM, () => problem(409, 'match_concluded'));
		await start();
		await room.confirm();
		expect(room.notice).not.toBeNull();
		server.on('post', CONFIRM, sequence(serverError()));
		await room.confirm();
		expect(room.notice).toBeNull();
	});

	it('refetch after a team mismatch, with no notice', async () => {
		const { start, server, room } = setup(reported);
		server.on('post', CONFIRM, () =>
			problem(422, 'validation_error', {
				errors: [
					{
						loc: ['body', 'payload', 'scores'],
						msg: 'List each team',
						type: 'team_mismatch'
					}
				]
			})
		);
		await start();
		await room.confirm();
		expect(server.calls('get', MATCH)).toHaveLength(1);
		expect(room.notice).toBeNull();
	});

	it('keep the old match when the refetch fails, with the default copy', async () => {
		const { start, server, room } = setup(reported, networkError());
		server.on('post', CONFIRM, () => problem(409, 'scores_changed'));
		await start();
		await room.confirm();
		expect(room.match).toEqual(reported);
		expect(room.notice?.text).toBe('The result changed. Check it again before you confirm.');
	});
});
