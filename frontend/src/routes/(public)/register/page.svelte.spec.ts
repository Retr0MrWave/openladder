import { afterEach, describe, expect, it, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../layout.css';
import { session } from '#lib/stores/session.svelte.ts';
import { mockApi, ok } from '#lib/testing/api.ts';
import { goto } from '#lib/testing/app-navigation.ts';
import { resetAppState, setPage } from '#lib/testing/app-state.svelte.ts';
import { alice } from '#lib/testing/fixtures.ts';
import { toasts } from '#lib/ui/toast.svelte.ts';
import Page from './+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

function show(path: string) {
	setPage({ url: new URL(path, 'http://localhost') });
	return render(Page);
}

afterEach(() => {
	session.signedOut();
	toasts.clear();
	resetAppState();
	vi.clearAllMocks();
});

describe('the registration page', () => {
	it('names the page and has the form', async () => {
		await show('/register');

		await expect
			.element(page.getByRole('heading', { level: 1 }))
			.toHaveTextContent('Create an account');
		expect(document.title).toBe('Create an account · OpenLadder');
		await expect.element(page.getByRole('textbox', { name: 'Username' })).toBeVisible();
		await expect.element(page.getByRole('button', { name: 'Create account' })).toBeVisible();
	});

	it.each([
		['/register', '/login'],
		['/register?next=%2Fplay', '/login?next=%2Fplay'],
		['/register?next=%2Fadmin%2F', '/login']
	])('links to sign-in from %s, keeping a safe next', async (path, link) => {
		await show(path);
		await expect
			.element(page.getByRole('link', { name: 'Sign in' }))
			.toHaveAttribute('href', link);
	});

	it('goes where the query says once registered', async () => {
		const server = mockApi();
		server.on('post', '/api/v1/auth/register', () => ok(alice, 201));
		await show('/register?next=%2Fstats');

		await page.getByRole('textbox', { name: 'Username' }).fill('alice');
		await page.getByLabelText('Password', { exact: true }).fill('Tennis4ever');
		await page.getByLabelText('Confirm password', { exact: true }).fill('Tennis4ever');
		await page.getByRole('button', { name: 'Create account' }).click();

		await vi.waitFor(() => expect(goto).toHaveBeenCalledWith('/stats', { replace: true }));
	});
});
