import { describe, expect, it } from 'vitest';
import type { MatchOut } from '#lib/api/client.ts';
import { aMatch, alice, aUser, bob, carol, dave, userRef } from '#lib/testing/fixtures.ts';
import {
	conflictNotice,
	describeChanges,
	draftLine,
	reporterOf,
	resultOf,
	sameResult,
	type Change
} from './changes.ts';

const texts = (changes: Change[]) => changes.map((change) => change.text);

/** `match` with team `index` renamed. */
const renamed = (match: MatchOut, index: number, name: string): MatchOut => ({
	...match,
	teams: match.teams.map((team) => (team.index === index ? { ...team, name } : team))
});

const singles = (options: Parameters<typeof aMatch>[0] = {}) =>
	aMatch({ teams: [[alice], [bob]], ...options });
const doubles = (options: Parameters<typeof aMatch>[0] = {}) =>
	aMatch({
		teams: [
			[alice, carol],
			[bob, dave]
		],
		...options
	});

describe('the result', () => {
	it('is null until every team has a score', () => {
		expect(resultOf(singles())).toBeNull();
		expect(resultOf(singles({ scores: [11, null] }))).toBeNull();
		expect(resultOf(singles({ scores: [11, 7] }))).toEqual([11, 7]);
	});

	it('compares scores in team order', () => {
		expect(sameResult([11, 7], [11, 7])).toBe(true);
		expect(sameResult([11, 7], [7, 11])).toBe(false);
		expect(sameResult(null, [11, 7])).toBe(false);
		expect(sameResult(null, null)).toBe(false);
	});

	it('names the reporter: the only player who has confirmed', () => {
		expect(reporterOf(singles({ scores: [11, 7], confirmed: ['bob'] }))).toEqual(userRef(bob));
		expect(reporterOf(doubles({ scores: [11, 7], confirmed: ['bob', 'carol'] }))).toBeNull();
		expect(reporterOf(singles())).toBeNull();
	});

	it('quotes a draft only when every team is filled', () => {
		const match = singles();
		expect(draftLine({ 0: '11', 1: ' 6 ' }, match)).toBe('11 – 6');
		expect(draftLine({ 0: '11', 1: '' }, match)).toBeNull();
		expect(draftLine({ 0: '11' }, match)).toBeNull();
		expect(draftLine(null, match)).toBeNull();
	});
});

describe('describing a change', () => {
	const me = alice.id;

	it('says nothing when nothing changed', () => {
		const match = singles({ scores: [11, 7], confirmed: ['bob'] });
		expect(describeChanges(match, structuredClone(match), { me })).toEqual([]);
	});

	it('asks me to confirm a result someone else reported', () => {
		const prev = singles();
		const next = singles({ scores: [11, 7], confirmed: ['bob'] });
		expect(describeChanges(prev, next, { me })).toEqual([
			{ kind: 'reported', text: 'bob reported 11 – 7. Please confirm.' }
		]);
	});

	it('says "someone" when the reporter is unclear', () => {
		const prev = doubles();
		const next = doubles({ scores: [11, 7], confirmed: ['bob', 'dave'] });
		expect(texts(describeChanges(prev, next, { me }))).toEqual([
			'Someone reported 11 – 7. Please confirm.'
		]);
	});

	it('says nothing about my own report', () => {
		const prev = singles();
		const next = singles({ scores: [11, 7], confirmed: ['alice'] });
		expect(describeChanges(prev, next, { me, own: 'report' })).toEqual([]);
	});

	it('tells me about a report I made elsewhere', () => {
		const prev = singles();
		const next = singles({ scores: [11, 7], confirmed: ['alice'] });
		expect(texts(describeChanges(prev, next, { me }))).toEqual(['You reported 11 – 7.']);
	});

	it('quotes my draft when a report overtakes it', () => {
		const prev = singles();
		const next = singles({ scores: [11, 7], confirmed: ['bob'] });
		expect(describeChanges(prev, next, { me, draft: { 0: '11', 1: '6' } })).toEqual([
			{
				kind: 'overtaken',
				text: 'bob reported 11 – 7 while you were entering a result. You entered 11 – 6.'
			}
		]);
	});

	it('mentions a half-typed draft without quoting it', () => {
		const prev = singles();
		const next = singles({ scores: [11, 7], confirmed: ['bob'] });
		expect(texts(describeChanges(prev, next, { me, draft: { 0: '11', 1: '' } }))).toEqual([
			'bob reported 11 – 7 while you were entering a result.'
		]);
	});

	it('ignores an empty draft', () => {
		const prev = singles();
		const next = singles({ scores: [11, 7], confirmed: ['bob'] });
		expect(describeChanges(prev, next, { me, draft: { 0: '', 1: ' ' } })[0].kind).toBe(
			'reported'
		);
	});

	it('treats a different result between two polls as a new report', () => {
		const prev = singles({ scores: [11, 7], confirmed: ['bob'] });
		const next = singles({ scores: [7, 11], confirmed: ['bob'] });
		expect(texts(describeChanges(prev, next, { me }))).toEqual([
			'bob reported 7 – 11. Please confirm.'
		]);
	});

	it('names each player who confirmed', () => {
		const prev = doubles({ scores: [11, 7], confirmed: ['bob'], me: 'alice' });
		const next = doubles({ scores: [11, 7], confirmed: ['bob', 'carol', 'dave'], me: 'alice' });
		expect(describeChanges(prev, next, { me })).toEqual([
			{ kind: 'confirmed', text: 'carol confirmed.' },
			{ kind: 'confirmed', text: 'dave confirmed.' }
		]);
	});

	it('says nothing about my own confirmation', () => {
		const prev = doubles({ scores: [11, 7], confirmed: ['bob'] });
		const next = doubles({ scores: [11, 7], confirmed: ['bob', 'alice'] });
		expect(describeChanges(prev, next, { me, own: 'confirm' })).toEqual([]);
	});

	it('asks again when the same result was rejected and reported again between polls', () => {
		const prev = doubles({ scores: [11, 7], confirmed: ['bob', 'alice'] });
		const next = doubles({ scores: [11, 7], confirmed: ['bob'] });
		expect(describeChanges(prev, next, { me })).toEqual([
			{ kind: 'reported', text: 'bob reported 11 – 7 again. Please confirm.' }
		]);
		const mine = doubles({ scores: [11, 7], confirmed: ['alice'] });
		expect(describeChanges(prev, mine, { me, own: 'report' })).toEqual([]);
		expect(texts(describeChanges(prev, mine, { me }))).toEqual(['You reported 11 – 7 again.']);
	});

	it('tells me a result was rejected', () => {
		const prev = singles({ scores: [11, 7], confirmed: ['alice'] });
		const next = singles();
		expect(describeChanges(prev, next, { me })).toEqual([
			{ kind: 'rejected', text: 'The result was rejected. Report the correct score.' }
		]);
		expect(describeChanges(prev, next, { me, own: 'reject' })).toEqual([]);
	});

	it('gives my new rating when the match finishes', () => {
		const prev = singles({ scores: [11, 7], confirmed: ['bob'] });
		const next = singles({ scores: [11, 7], confirmed: ['alice', 'bob'] });
		expect(describeChanges(prev, next, { me, own: 'confirm' })).toEqual([
			{ kind: 'concluded', text: 'Match finished. Your rating is 1512, up 12.' }
		]);
		expect(texts(describeChanges(prev, next, { me: bob.id }))).toEqual([
			'Match finished. Your rating is 1488, down 12.'
		]);
	});

	it.each([
		[0, 'Match finished. Your rating is 1500, unchanged.'],
		[null, 'Match finished. Your rating is 1500.']
	])('says how a change of %s reads', (rating_delta, text) => {
		const prev = singles({ scores: [11, 7], confirmed: ['bob'] });
		const next = singles({ scores: [11, 7], confirmed: ['alice', 'bob'] });
		next.teams[0].players[0] = {
			...next.teams[0].players[0],
			rating_after: 1500,
			rating_delta
		};
		expect(texts(describeChanges(prev, next, { me }))).toEqual([text]);
	});

	it('finishes without a rating for a legacy row', () => {
		const prev = singles({ scores: [11, 7], confirmed: ['bob'] });
		const next = singles({ scores: [11, 7], confirmed: ['alice', 'bob'] });
		next.teams[0].players[0] = {
			...next.teams[0].players[0],
			rating_after: null,
			provisional: null,
			rating_delta: null
		};
		expect(texts(describeChanges(prev, next, { me }))).toEqual(['Match finished.']);
	});
});

describe('describing a rename', () => {
	const me = alice.id;

	it("names nobody for the other team's rename", () => {
		const prev = doubles();
		expect(describeChanges(prev, renamed(prev, 1, 'Smashers'), { me })).toEqual([
			{ kind: 'renamed', text: "The other team is now called 'Smashers'." }
		]);
	});

	it('numbers the team when there are three or more', () => {
		const prev = aMatch({
			teams: [
				[alice, carol],
				[bob, dave],
				[aUser({ id: 5, username: 'erin' }), aUser({ id: 6, username: 'frank' })]
			]
		});
		expect(texts(describeChanges(prev, renamed(prev, 2, 'Third'), { me }))).toEqual([
			"Team 3 is now called 'Third'."
		]);
	});

	it('names the only member of a renamed team', () => {
		const prev = singles();
		expect(texts(describeChanges(prev, renamed(prev, 1, 'Bobcats'), { me }))).toEqual([
			"bob renamed their team to 'Bobcats'."
		]);
	});

	it('names nobody for my own team', () => {
		const prev = doubles();
		expect(texts(describeChanges(prev, renamed(prev, 0, 'Aces'), { me }))).toEqual([
			"Your team was renamed to 'Aces'."
		]);
	});

	it('says nothing about my own rename', () => {
		const prev = doubles();
		expect(describeChanges(prev, renamed(prev, 0, 'Aces'), { me, own: 'rename' })).toEqual([]);
	});

	it('keeps a name as text', () => {
		const prev = singles();
		const name = '<img src=x onerror=alert(1)>';
		expect(texts(describeChanges(prev, renamed(prev, 1, name), { me }))).toEqual([
			`bob renamed their team to '${name}'.`
		]);
	});
});

describe('a conflict notice', () => {
	const me = alice.id;
	const reported = singles({ scores: [11, 7], confirmed: ['bob'] });
	const sent = (a: number, b: number) => [
		{ team_index: 0, score: a },
		{ team_index: 1, score: b }
	];

	it('is silent when the stored report equals mine', () => {
		const after = singles({ scores: [11, 6], confirmed: ['alice'] });
		expect(
			conflictNotice('report', 'scores_already_reported', {
				before: singles(),
				after,
				sent: sent(11, 6),
				me
			})
		).toBeNull();
	});

	it('quotes both results when someone else reported first', () => {
		expect(
			conflictNotice('report', 'scores_already_reported', {
				before: singles(),
				after: reported,
				sent: sent(11, 6),
				me
			})
		).toEqual({
			tone: 'warning',
			text: 'bob already reported 11 – 7. You entered 11 – 6. Check it below.',
			highlight: []
		});
	});

	it('falls back to the default copy when the refetch failed', () => {
		expect(
			conflictNotice('report', 'scores_already_reported', {
				before: singles(),
				after: singles(),
				sent: sent(11, 6),
				me
			})?.text
		).toBe('Someone already reported a result. Check it below.');
	});

	it('highlights the scores that changed', () => {
		const after = singles({ scores: [7, 11], confirmed: ['bob'] });
		expect(
			conflictNotice('confirm', 'scores_changed', { before: reported, after, me })
		).toEqual({
			tone: 'warning',
			text: 'The result changed to 7 – 11. Check it again before you confirm.',
			highlight: [0, 1]
		});
		const one = singles({ scores: [11, 9], confirmed: ['bob'] });
		expect(
			conflictNotice('reject', 'scores_changed', { before: reported, after: one, me })
				?.highlight
		).toEqual([1]);
	});

	it('quotes the result the request sent, even if a poll has shown the change', () => {
		const after = singles({ scores: [7, 11], confirmed: ['bob'] });
		const sent = [
			{ team_index: 0, score: 11 },
			{ team_index: 1, score: 7 }
		];
		expect(
			conflictNotice('reject', 'scores_changed', { before: after, after, sent, me })
		).toEqual({
			tone: 'warning',
			text: 'The result changed to 7 – 11. Check it again before you confirm.',
			highlight: [0, 1]
		});
	});

	it('asks for a new report when the result was withdrawn under a confirm', () => {
		expect(
			conflictNotice('confirm', 'scores_not_reported', {
				before: reported,
				after: singles(),
				me
			})
		).toEqual({
			tone: 'warning',
			text: 'The result was withdrawn. Report the score again.',
			highlight: []
		});
	});

	it('is silent when a reject finds the result already gone', () => {
		expect(
			conflictNotice('reject', 'scores_not_reported', {
				before: reported,
				after: singles(),
				me
			})
		).toBeNull();
	});

	it('gives the final result of a finished match', () => {
		const after = singles({ scores: [11, 9], confirmed: ['alice', 'bob'] });
		expect(
			conflictNotice('confirm', 'match_concluded', { before: reported, after, me })
		).toEqual({
			tone: 'info',
			text: 'This match already finished with 11 – 9.',
			highlight: []
		});
		expect(
			conflictNotice('rename', 'match_concluded', { before: reported, after, me })?.text
		).toBe("The match has finished. Names can't change any more.");
	});

	it('follows the refetched state after a race', () => {
		const finished = singles({ scores: [11, 9], confirmed: ['alice', 'bob'] });
		expect(
			conflictNotice('confirm', 'scores_changed', { before: reported, after: finished, me })
				?.text
		).toBe('This match already finished with 11 – 9.');
		expect(
			conflictNotice('reject', 'scores_changed', { before: reported, after: singles(), me })
				?.text
		).toBe('The result was withdrawn. Report the score again.');
	});

	it('has nothing to say about other failures', () => {
		expect(
			conflictNotice('confirm', 'network', { before: reported, after: reported, me })
		).toBeNull();
	});
});
