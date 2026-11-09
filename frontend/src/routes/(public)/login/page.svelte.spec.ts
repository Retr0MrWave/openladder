import { afterEach, describe, expect, it, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../layout.css';
import { messages } from '#lib/api/messages.ts';
import { session } from '#lib/stores/session.svelte.ts';
import { mockApi, ok } from '#lib/testing/api.ts';
import { goto } from '#lib/testing/app-navigation.ts';
import { resetAppState, setPage } from '#lib/testing/app-state.svelte.ts';
import { alice } from '#lib/testing/fixtures.ts';
import Page from './+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

function show(path: string) {
	setPage({ url: new URL(path, 'http://localhost') });
	return render(Page);
}

afterEach(() => {
	session.signedOut();
	resetAppState();
	vi.clearAllMocks();
});

describe('the login page', () => {
	it('names the page and has the form', async () => {
		await show('/login');

		await expect.element(page.getByRole('heading', { level: 1 })).toHaveTextContent('Sign in');
		expect(document.title).toBe('Sign in · OpenLadder');
		await expect.element(page.getByRole('textbox', { name: 'Username' })).toBeVisible();
		await expect.element(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
	});

	it.each([
		['/login?reason=expired&next=%2Fplay', messages.unauthorized],
		['/login?next=%2Fplay', 'Please sign in to continue.'],
		['/login?signed_out=1', 'Thanks for playing, see you later!']
	])('explains why it shows for %s', async (path, notice) => {
		await show(path);
		await expect.element(page.getByRole('status')).toHaveTextContent(notice);
	});

	it('has no notice when the user just came here', async () => {
		await show('/login');
		await expect.element(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
		expect(page.getByRole('status').elements()).toHaveLength(0);
	});

	it.each([
		['/login', '/register'],
		['/login?next=%2Fplay', '/register?next=%2Fplay'],
		['/login?next=%2Fmatches%2F3%3Fx%3D1', '/register?next=%2Fmatches%2F3%3Fx%3D1'],
		['/login?next=%2F%2Fevil.example', '/register']
	])('links to registration from %s, keeping a safe next', async (path, link) => {
		await show(path);
		await expect
			.element(page.getByRole('link', { name: 'Create one' }))
			.toHaveAttribute('href', link);
	});

	it('goes where the query says once signed in', async () => {
		const server = mockApi();
		server.on('post', '/api/v1/auth/login', () => ok(alice));
		await show('/login?next=%2Fmatches%2F3&reason=expired');

		await page.getByRole('textbox', { name: 'Username' }).fill('alice');
		await page.getByLabelText('Password', { exact: true }).fill('s3cret');
		await page.getByRole('button', { name: 'Sign in' }).click();

		await vi.waitFor(() => expect(goto).toHaveBeenCalledWith('/matches/3', { replace: true }));
	});
});
