import { describe, expect, it } from 'vitest';
import { href, loginHref, safeNext, withQuery } from './nav';

const ORIGIN = 'https://openladder.example';

describe('href', () => {
	it('links to every page', () => {
		expect(href.home()).toBe('/');
		expect(href.play()).toBe('/play');
		expect(href.game(3)).toBe('/play/3');
		expect(href.match(42)).toBe('/matches/42');
		expect(href.currentMatch()).toBe('/matches/current');
		expect(href.stats()).toBe('/stats');
		expect(href.login()).toBe('/login');
	});

	it('puts list state in the query, leaving out the first page', () => {
		expect(href.history()).toBe('/history');
		expect(href.history({ game: 2 })).toBe('/history?game=2');
		expect(href.history({ game: 2, page: 3 })).toBe('/history?game=2&page=3');
		expect(href.history({ page: 1 })).toBe('/history');
		expect(href.gameStats(5)).toBe('/stats/5');
		expect(href.gameStats(5, 2)).toBe('/stats/5?page=2');
		expect(href.register('/play')).toBe('/register?next=%2Fplay');
	});

	it('leaves out undefined params', () => {
		expect(withQuery(href.play(), { a: undefined, b: 'x y' })).toBe('/play?b=x+y');
	});
});

describe('loginHref', () => {
	it('comes back to the page, query included', () => {
		expect(loginHref({ pathname: '/stats', search: '?page=2' })).toBe(
			'/login?next=%2Fstats%3Fpage%3D2'
		);
	});

	it('leaves out next for Home', () => {
		expect(loginHref({ pathname: '/', search: '' })).toBe('/login');
		expect(loginHref({ pathname: '/', search: '' }, 'expired')).toBe('/login?reason=expired');
	});

	it('says why', () => {
		expect(loginHref({ pathname: '/play', search: '' }, 'expired')).toBe(
			'/login?next=%2Fplay&reason=expired'
		);
	});
});

describe('safeNext', () => {
	it.each([
		['/matches/3', '/matches/3'],
		['/no/such/page?x=1', '/no/such/page?x=1'],
		['/stats/2?page=3#me', '/stats/2?page=3#me'],
		['/', '/'],
		['/loginx', '/loginx'],
		['/x/../play', '/play']
	])('keeps the app path %s', (raw, expected) => {
		expect(safeNext(raw, ORIGIN)).toBe(expected);
	});

	it.each([
		'//evil.example',
		'//evil.example/path',
		'/\\evil.example',
		'/\t/evil.example',
		'/.//evil.example',
		'/x/..//evil.example',
		'/./\\evil.example',
		'/%2e//evil.example',
		'/x/%2E%2E//evil.example/path?q=1',
		'https://evil.example/x',
		`${ORIGIN}/play`,
		'javascript:alert(1)',
		'play',
		'/login',
		'/login?next=/x',
		'/register',
		'/register/',
		'/api/v1/me',
		'/api',
		'/admin/',
		'/static/admin/css/base.css',
		'',
		null
	])('sends %j home', (raw) => {
		expect(safeNext(raw, ORIGIN)).toBe('/');
	});

	it('uses the page origin by default', () => {
		expect(safeNext('/play')).toBe('/play');
	});
});
