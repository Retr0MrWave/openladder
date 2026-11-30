import { describe, expect, it, onTestFailed, vi } from 'vitest';
import { api, type ErrorCode, type MatchmakingStatusOut, type UserOut } from '#lib/api/client.ts';
import { run } from '#lib/api/result.ts';
import {
	deferred,
	mockApi,
	networkError,
	ok,
	problem,
	sequence,
	serverError,
	type MockResponse
} from './api.ts';
import {
	aCurrentUser,
	aGame,
	aGameStats,
	aHistoryPage,
	aLeaderboardEntry,
	aLeaderboardPage,
	alice,
	aMatch,
	aMatchSummary,
	aRatingHistory,
	aStats,
	aStatus,
	aUser,
	bob,
	carol,
	dave
} from './fixtures.ts';

const STATUS = '/api/v1/matchmaking/status';

describe('routes', () => {
	it('hand path parameters, the query and the body to the handler', async () => {
		const server = mockApi();
		document.cookie = 'csrftoken=abc; path=/';
		server.on('put', '/api/v1/matches/{match_id}/team-name', ({ params, body, request }) => {
			expect(params).toEqual({ match_id: '7' });
			expect(body.name).toBe('Aces');
			expect(request.method).toBe('PUT');
			return ok(aMatch({ id: 7 }));
		});
		server.on('get', '/api/v1/me/matches', ({ query }) => {
			expect(query.get('page_size')).toBe('5');
			return ok(aHistoryPage());
		});

		const renamed = await api.PUT('/api/v1/matches/{match_id}/team-name', {
			params: { path: { match_id: 7 } },
			body: { name: 'Aces' }
		});
		const history = await api.GET('/api/v1/me/matches', {
			params: { query: { page_size: 5 } }
		});

		expect(renamed.data?.id).toBe(7);
		expect(history.data?.count).toBe(1);
	});

	it('prefer a path without parameters, whichever came first', async () => {
		const server = mockApi();
		server.on('get', '/api/v1/matches/{match_id}', () => ok(aMatch({ id: 1 })));
		server.on('get', '/api/v1/matches/current', () => ok(aMatch({ id: 2 })));

		const current = await api.GET('/api/v1/matches/current');
		const other = await api.GET('/api/v1/matches/{match_id}', {
			params: { path: { match_id: 5 } }
		});

		expect(current.data?.id).toBe(2);
		expect(other.data?.id).toBe(1);
	});

	it('tell methods apart', async () => {
		const server = mockApi();
		document.cookie = 'csrftoken=abc; path=/';
		server.on('get', '/api/v1/matches/{match_id}', () => ok(aMatch()));
		server.on('post', '/api/v1/matches/{match_id}/scores', () => ok(aMatch()));
		server.on('put', '/api/v1/matchmaking/ticket', () => ok(aStatus('searching')));
		server.on('delete', '/api/v1/matchmaking/ticket', () => ok(aStatus('not_searching')));

		const { data } = await api.DELETE('/api/v1/matchmaking/ticket');

		expect(data?.status).toBe('not_searching');
	});

	it('replace an earlier handler for the same route', async () => {
		const server = mockApi();
		server.on('get', '/api/v1/me', () => ok(alice));
		server.on('get', '/api/v1/me', () => ok(bob));

		const { data } = await api.GET('/api/v1/me');

		expect(data).toEqual(bob);
	});

	it('are checked by the compiler', () => {
		const server = mockApi();

		// @ts-expect-error there is no such path
		server.on('get', '/api/v1/nope', () => ok({}));
		// @ts-expect-error the method isn't allowed on this path
		server.on('post', '/api/v1/games', () => ok([]));
		// @ts-expect-error the body doesn't match UserOut
		server.on('get', '/api/v1/me', () => ok({ id: 1 }));

		expect(server.calls()).toEqual([]);
	});
});

describe('calls', () => {
	it('records every request, and filters by method and route', async () => {
		const server = mockApi();
		document.cookie = 'csrftoken=abc; path=/';
		server.on('get', '/api/v1/games/{game_id}', ({ params }) =>
			ok(aGame({ id: Number(params.game_id) }))
		);
		server.on('post', '/api/v1/matchmaking/heartbeat', () => ok(aStatus('searching')));
		server.on('put', '/api/v1/matchmaking/ticket', () => ok(aStatus('searching')));

		await api.GET('/api/v1/games/{game_id}', { params: { path: { game_id: 7 } } });
		await api.POST('/api/v1/matchmaking/heartbeat');
		await api.PUT('/api/v1/matchmaking/ticket', { body: { queue_id: 3 } });

		expect(server.calls().map(({ method, path }) => `${method} ${path}`)).toEqual([
			'get /api/v1/games/7',
			'post /api/v1/matchmaking/heartbeat',
			'put /api/v1/matchmaking/ticket'
		]);
		expect(server.calls('get')).toHaveLength(1);
		expect(server.calls('post', '/api/v1/games/{game_id}')).toHaveLength(0);
		expect(server.calls('get', '/api/v1/games/{game_id}')[0].path).toBe('/api/v1/games/7');
		expect(server.calls('put', '/api/v1/matchmaking/ticket')[0].body).toEqual({ queue_id: 3 });
	});

	it('includes the query and the headers', async () => {
		const server = mockApi();
		server.on('get', '/api/v1/me/matches', () => ok(aHistoryPage()));

		await api.GET('/api/v1/me/matches', { params: { query: { page: 2 } } });

		const [call] = server.calls('get', '/api/v1/me/matches');
		expect(call.query.get('page')).toBe('2');
		expect(call.headers).toBeInstanceOf(Headers);
	});
});

describe('replies', () => {
	it('ok(undefined, 204) has no body', async () => {
		const server = mockApi();
		document.cookie = 'csrftoken=abc; path=/';
		server.on('post', '/api/v1/auth/logout', () => ok(undefined, 204));

		const { data, response } = await api.POST('/api/v1/auth/logout');

		expect(response.status).toBe(204);
		expect(data).toBeUndefined();
	});

	it('ok() takes a status', async () => {
		const server = mockApi();
		document.cookie = 'csrftoken=abc; path=/';
		server.on('post', '/api/v1/auth/register', () => ok(aCurrentUser(), 201));

		const { response } = await api.POST('/api/v1/auth/register', {
			body: { username: 'alice', password: 'secret' }
		});

		expect(response.status).toBe(201);
	});

	it('problem() has the ErrorOut shape', async () => {
		const server = mockApi();
		server.on('get', '/api/v1/me', () =>
			problem(422, 'validation_error', {
				detail: 'Invalid input',
				errors: [{ loc: ['body', 'payload', 'name'], msg: 'Required', type: 'missing' }]
			})
		);

		const result = await run(api.GET('/api/v1/me'));

		expect(result).toMatchObject({
			ok: false,
			problem: {
				status: 422,
				code: 'validation_error' satisfies ErrorCode,
				detail: 'Invalid input',
				fields: { name: ['Required'] }
			}
		});
	});

	it('serverError() is the HTML page Django sends', async () => {
		const server = mockApi();
		server.on('get', '/api/v1/me', () => serverError());

		const { response } = await api.GET('/api/v1/me');

		expect(response.status).toBe(500);
		expect(response.headers.get('Content-Type')).toBe('text/html');
	});

	it('networkError() rejects the fetch with a TypeError', async () => {
		const server = mockApi();
		server.on('get', '/api/v1/me', () => networkError());

		await expect(api.GET('/api/v1/me')).rejects.toBeInstanceOf(TypeError);
	});

	it('sequence() gives each reply in turn, then repeats the last', async () => {
		const server = mockApi();
		server.on(
			'get',
			STATUS,
			sequence(ok(aStatus('searching')), ok(aStatus('paused')), ok(aStatus('not_searching')))
		);

		const statuses = [];
		for (let poll = 0; poll < 4; poll++) {
			const { data } = await api.GET(STATUS);
			statuses.push(data?.status + (data?.ticket?.is_active === false ? ' (paused)' : ''));
		}

		expect(statuses).toEqual([
			'searching',
			'searching (paused)',
			'not_searching',
			'not_searching'
		]);
	});
});

describe('deferred', () => {
	it('keeps a request pending until it is resolved', async () => {
		const server = mockApi();
		const pending = deferred<MatchmakingStatusOut>();
		server.on('get', STATUS, pending.handler);
		const settled = vi.fn();

		const call = api.GET(STATUS).finally(settled);
		await vi.waitFor(() => expect(server.calls('get', STATUS)).toHaveLength(1));
		expect(settled).not.toHaveBeenCalled();

		pending.resolve(ok(aStatus('searching')));

		expect((await call).data?.status).toBe('searching');
	});

	it('rejects with the reason when the request aborts', async () => {
		const server = mockApi();
		server.on('get', STATUS, deferred<MatchmakingStatusOut>().handler);
		const controller = new AbortController();
		const reason = new DOMException('Stopped', 'AbortError');

		const call = api.GET(STATUS, { signal: controller.signal });
		await vi.waitFor(() => expect(server.calls('get', STATUS)).toHaveLength(1));
		controller.abort(reason);

		await expect(call).rejects.toBe(reason);
	});
});

describe('a handler that never resolves', () => {
	it('rejects when the request aborts', async () => {
		const server = mockApi();
		server.on('get', STATUS, () => new Promise<MockResponse<never>>(() => {}));
		const controller = new AbortController();

		const call = api.GET(STATUS, { signal: controller.signal });
		await vi.waitFor(() => expect(server.calls('get', STATUS)).toHaveLength(1));
		controller.abort();

		await expect(call).rejects.toMatchObject({ name: 'AbortError' });
	});
});

describe('the CSRF route', () => {
	it('sets the cookie by default', async () => {
		mockApi();

		const { data } = await api.GET('/api/v1/auth/csrf');

		expect(data).toEqual({ csrf_token: 'test-token' });
		expect(document.cookie).toContain('csrftoken=test-token');
	});
});

describe('after a test', () => {
	const realFetch = globalThis.fetch;

	it('sets a cookie and stubs fetch', async () => {
		mockApi();
		document.cookie = 'csrftoken=abc; path=/';

		expect(globalThis.fetch).not.toBe(realFetch);
	});

	it('finds both gone', () => {
		expect(globalThis.fetch).toBe(realFetch);
		expect(document.cookie).not.toContain('csrftoken');
	});
});

describe('a mistake', () => {
	let unmatched: string | undefined;
	let thrown: string | undefined;

	// `it.fails` flips the result, so these record why they failed, for the test after each

	it.fails('fails the test when a request has no route', async () => {
		onTestFailed(({ task }) => void (unmatched = task.result?.errors?.[0]?.message));
		mockApi();

		const response = await fetch('/api/v1/nope?page=1', { method: 'POST' });

		expect(response.status).toBe(599);
	});

	it('names the request that had no route', () => {
		expect(unmatched).toBe('mockApi: no route for POST /api/v1/nope');
	});

	it.fails('fails the test when a handler throws', async () => {
		onTestFailed(({ task }) => void (thrown = task.result?.errors?.[0]?.message));
		const server = mockApi();
		server.on('get', '/api/v1/me', () => {
			throw new Error('Wrong body');
		});

		const result = await run(api.GET('/api/v1/me'));

		expect(result.ok).toBe(false);
	});

	it('names the handler that threw', () => {
		expect(thrown).toBe('mockApi: the GET /api/v1/me handler threw: Error: Wrong body');
	});
});

describe('fixtures', () => {
	describe('aMatch', () => {
		it('awaits scores until every team has one', () => {
			expect(aMatch().status).toBe('awaiting_scores');
			expect(aMatch({ scores: [11, null] }).status).toBe('awaiting_scores');
		});

		it('awaits confirmation from the players who have not confirmed', () => {
			const options = { scores: [11, 7], confirmed: ['alice'] };

			const reporter = aMatch({ ...options, me: 'alice' });
			const opponent = aMatch({ ...options, me: 'bob' });

			expect(reporter.status).toBe('awaiting_confirmation');
			expect(reporter.needs_my_confirmation).toBe(false);
			expect(opponent.needs_my_confirmation).toBe(true);
		});

		it('never needs my confirmation before the result is complete', () => {
			expect(aMatch({ scores: [11, null], me: 'bob' }).needs_my_confirmation).toBe(false);
		});

		it('concludes when every player has confirmed', () => {
			const match = aMatch({ scores: [11, 7], confirmed: ['alice', 'bob'] });

			expect(match.status).toBe('concluded');
			expect(match.needs_my_confirmation).toBe(false);
		});

		it('finds my team', () => {
			const teams = [
				[alice, bob],
				[carol, dave]
			];

			expect(aMatch({ teams, me: 'bob' }).my_team_index).toBe(0);
			expect(aMatch({ teams, me: 'dave' }).my_team_index).toBe(1);
			expect(aMatch({ teams }).my_team_index).toBe(0);
		});

		it('lists teams and players in order, with team names like the server', () => {
			const match = aMatch({
				teams: [[alice, bob], [carol]],
				scores: [3, 5],
				confirmed: ['bob']
			});

			expect(match.teams.map((team) => [team.index, team.name, team.score])).toEqual([
				[0, 'Team 1', 3],
				[1, 'Team 2', 5]
			]);
			expect(
				match.teams[0].players.map((player) => [
					player.user.username,
					player.score_confirmed
				])
			).toEqual([
				['alice', false],
				['bob', true]
			]);
		});

		it('shows rating changes only once concluded', () => {
			const open = aMatch({ scores: [11, 7] });
			const concluded = aMatch({ scores: [11, 7], confirmed: ['alice', 'bob'] });

			expect(open.teams[0].players[0]).toMatchObject({
				rating_after: null,
				provisional: null,
				rating_delta: null
			});
			expect(concluded.teams[0].players[0]).toMatchObject({
				rating_after: 1512,
				provisional: false,
				rating_delta: 12
			});
			expect(concluded.teams[1].players[0].rating_delta).toBe(-12);
		});

		it('takes a status, for states that can not be derived', () => {
			expect(aMatch({ scores: [11, 7], status: 'awaiting_scores' }).status).toBe(
				'awaiting_scores'
			);
		});

		it('rejects options the server could not send', () => {
			expect(() => aMatch({ me: 'nobody' })).toThrow("nobody isn't a player");
			expect(() => aMatch({ scores: [1] })).toThrow('Give one score per team');
		});
	});

	describe('aStatus', () => {
		it.each([
			['searching', 'searching', true],
			['paused', 'searching', false]
		] as const)('builds %s from a ticket', (kind, status, active) => {
			const built = aStatus(kind);

			expect(built.status).toBe(status);
			expect(built.ticket?.is_active).toBe(active);
		});

		it('has no ticket without a search', () => {
			expect(aStatus('not_searching').ticket).toBeNull();
			expect(aStatus('match_found').ticket).toBeNull();
		});

		it('has a match when one was found', () => {
			expect(aStatus('match_found').current_match_id).not.toBeNull();
		});

		it('takes the current match in every case', () => {
			expect(aStatus('searching', { current_match_id: 7 }).current_match_id).toBe(7);
		});
	});

	describe('aStats', () => {
		it('derives totals from the games', () => {
			const chess = aGameStats({
				game: { id: 2, name: 'Chess' },
				rating: 1700,
				matches_played: 3
			});
			const tennis = aGameStats({ rating: 1600, matches_played: 8 });

			const stats = aStats({ games: [tennis, chess] });

			expect(stats.matches_played).toBe(11);
			expect(stats.highest_rated_game).toEqual(chess);
			expect(stats.most_played_game).toEqual(tennis);
		});

		it('has neither without games', () => {
			expect(aStats({ games: [] })).toEqual({
				matches_played: 0,
				games: [],
				highest_rated_game: null,
				most_played_game: null
			});
		});

		it('has no most played game without matches', () => {
			expect(
				aStats({ games: [aGameStats({ matches_played: 0 })] }).most_played_game
			).toBeNull();
		});

		it('takes overrides', () => {
			expect(aStats({ matches_played: 99 }).matches_played).toBe(99);
		});
	});

	describe('pages', () => {
		it('count their items', () => {
			const items = [aMatchSummary({ id: 1 }), aMatchSummary({ id: 2 })];

			expect(aHistoryPage({ items }).count).toBe(2);
			expect(aHistoryPage({ items: [] }).count).toBe(0);
		});

		it('default to a leaderboard with me on it', () => {
			const page = aLeaderboardPage();

			expect(page.me).toEqual(page.items[0]);
			expect(aLeaderboardPage({ items: [] }).me).toBeNull();
		});

		it('take overrides', () => {
			const me = aLeaderboardEntry({ rank: null, provisional: true });

			expect(aLeaderboardPage({ me, count: 200, num_pages: 4 })).toMatchObject({
				me,
				count: 200,
				num_pages: 4
			});
		});
	});

	describe('aRatingHistory', () => {
		it('builds n points, oldest first, each following from the last', () => {
			const { points } = aRatingHistory(5);

			expect(points.map((point) => point.match_id)).toEqual([1, 2, 3, 4, 5]);
			expect(points[0].rating - points[0].rating_delta).toBe(1500);
			for (let index = 1; index < points.length; index++) {
				expect(points[index].rating - points[index].rating_delta).toBe(
					points[index - 1].rating
				);
				expect(Date.parse(points[index].created_at)).toBeGreaterThan(
					Date.parse(points[index - 1].created_at)
				);
			}
		});

		it('can be empty', () => {
			expect(aRatingHistory(0)).toEqual({ points: [] });
		});
	});

	it('builds users that can stand for the types they return', () => {
		const user: UserOut = aUser({ username: 'erin' });

		expect(user).toEqual({ id: 1, username: 'erin' });
	});
});
