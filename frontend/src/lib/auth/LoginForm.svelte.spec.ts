import { afterEach, describe, expect, it, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import type { CurrentUserOut } from '#lib/api/client.ts';
import { messages } from '#lib/api/messages.ts';
import { session } from '#lib/stores/session.svelte.ts';
import {
	deferred,
	mockApi,
	networkError,
	ok,
	problem,
	sequence,
	serverError
} from '#lib/testing/api.ts';
import { goto } from '#lib/testing/app-navigation.ts';
import { alice } from '#lib/testing/fixtures.ts';
import LoginForm from './LoginForm.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

const LOGIN = '/api/v1/auth/login';

const username = () => page.getByRole('textbox', { name: 'Username' });
const password = () => page.getByLabelText('Password', { exact: true });
const signIn = () => page.getByRole('button', { name: 'Sign in' });
const alert = () => page.getByRole('alert');

function mount(next: string | null = null) {
	const reload = vi.fn();
	const signedIn = vi.spyOn(session, 'signedIn');
	const result = render(LoginForm, { next, reload });
	return { reload, signedIn, result };
}

async function fillIn(name: string, secret: string) {
	await username().fill(name);
	await password().fill(secret);
}

const focused = (locator: ReturnType<typeof username>) =>
	expect(document.activeElement).toBe(locator.element());

afterEach(() => {
	session.signedOut();
	vi.restoreAllMocks();
	vi.clearAllMocks();
});

describe('LoginForm', () => {
	it('labels its fields for people and password managers', async () => {
		await mount();

		await expect.element(username()).toHaveAttribute('autocomplete', 'username');
		await expect.element(username()).toHaveAttribute('autocapitalize', 'none');
		await expect.element(username()).toHaveAttribute('autocorrect', 'off');
		await expect.element(username()).toHaveAttribute('spellcheck', 'false');
		await expect.element(username()).toHaveAttribute('maxlength', '150');
		await expect.element(password()).toHaveAttribute('type', 'password');
		await expect.element(password()).toHaveAttribute('autocomplete', 'current-password');
		await expect.element(signIn()).toHaveAttribute('type', 'submit');
		// Our messages, never the browser's bubbles
		expect(document.querySelector('form')?.noValidate).toBe(true);
	});

	it('asks for both fields without a request', async () => {
		const server = mockApi();
		await mount();
		await username().fill('   ');
		await signIn().click();

		await expect.element(username()).toHaveAttribute('aria-invalid', 'true');
		await expect.element(username()).toHaveAccessibleDescription('Enter your username');
		await expect.element(password()).toHaveAccessibleDescription('Enter your password');
		focused(username());
		expect(server.calls('post')).toHaveLength(0);
	});

	it('asks for the password alone when only that is missing', async () => {
		const server = mockApi();
		await mount();
		await username().fill('alice');
		await signIn().click();

		await expect.element(password()).toHaveAccessibleDescription('Enter your password');
		await expect.element(username()).not.toHaveAttribute('aria-invalid');
		focused(password());
		expect(server.calls('post')).toHaveLength(0);
	});

	it('clears a field’s error once it changes', async () => {
		mockApi();
		await mount();
		await signIn().click();
		await expect.element(username()).toHaveAttribute('aria-invalid', 'true');

		await username().fill('a');
		await expect.element(username()).not.toHaveAttribute('aria-invalid');
		await expect.element(password()).toHaveAttribute('aria-invalid', 'true');
	});

	it('signs in with the trimmed username, untrimmed password, then goes home', async () => {
		const server = mockApi();
		server.on('post', LOGIN, () => ok(alice));
		const { signedIn } = await mount();
		await fillIn('  alice ', ' s3cret ');
		await signIn().click();

		await vi.waitFor(() => expect(goto).toHaveBeenCalledWith('/', { replace: true }));
		expect(server.calls('post', LOGIN)[0].body).toEqual({
			username: 'alice',
			password: ' s3cret '
		});
		expect(signedIn).toHaveBeenCalledWith(alice);
		expect(session.user).toEqual(alice);
	});

	it.each([
		['/matches/3', '/matches/3'],
		['/stats/1?page=2', '/stats/1?page=2'],
		['//evil.example', '/'],
		['https://evil.example/', '/'],
		['/login', '/'],
		['/register?next=%2Fplay', '/']
	])('goes to next=%s only when it is safe (-> %s)', async (next, destination) => {
		const server = mockApi();
		server.on('post', LOGIN, () => ok(alice));
		await mount(next);
		await fillIn('alice', 's3cret');
		await signIn().click();

		await vi.waitFor(() => expect(goto).toHaveBeenCalledWith(destination, { replace: true }));
	});

	it('signs in by pressing Enter', async () => {
		const server = mockApi();
		server.on('post', LOGIN, () => ok(alice));
		await mount();
		await fillIn('alice', 's3cret');
		await userEvent.keyboard('{Enter}');

		await vi.waitFor(() => expect(goto).toHaveBeenCalledOnce());
		expect(server.calls('post', LOGIN)).toHaveLength(1);
	});

	it('keeps the username and asks for the password again when they don’t match', async () => {
		const server = mockApi();
		server.on('post', LOGIN, () => problem(400, 'invalid_credentials'));
		const { signedIn } = await mount();
		await fillIn('Alice', 'wrong');
		await signIn().click();

		await expect.element(alert()).toHaveTextContent(messages.invalid_credentials);
		await expect.element(alert()).toHaveTextContent('Usernames are case-sensitive.');
		await expect.element(username()).toHaveValue('Alice');
		await expect.element(password()).toHaveValue('');
		focused(password());
		expect(signedIn).not.toHaveBeenCalled();
		expect(goto).not.toHaveBeenCalled();
	});

	it('shows the alert again for a second failure', async () => {
		const server = mockApi();
		const answer = deferred<CurrentUserOut>();
		server.on('post', LOGIN, () => problem(400, 'invalid_credentials'));
		await mount();
		await fillIn('alice', 'wrong');
		await signIn().click();
		await expect.element(alert()).toBeVisible();

		// The alert leaves while the next attempt is out, so it is announced again when it fails
		server.on('post', LOGIN, answer.handler);
		await password().fill('wrong again');
		await signIn().click();
		await expect.element(alert()).not.toBeInTheDocument();
		answer.resolve(problem(400, 'invalid_credentials'));
		await expect.element(alert()).toBeVisible();
	});

	it('retries a stale CSRF token without the user noticing', async () => {
		const server = mockApi();
		server.on('post', LOGIN, sequence(problem(403, 'csrf_failed'), ok(alice)));
		const { signedIn } = await mount();
		await fillIn('alice', 's3cret');
		await signIn().click();

		await vi.waitFor(() => expect(signedIn).toHaveBeenCalledWith(alice));
		expect(server.calls('post', LOGIN)).toHaveLength(2);
		expect(goto).toHaveBeenCalledWith('/', { replace: true });
		await expect.element(alert()).not.toBeInTheDocument();
	});

	it('offers a reload when the CSRF token still fails', async () => {
		const server = mockApi();
		server.on('post', LOGIN, () => problem(403, 'csrf_failed'));
		const { reload } = await mount();
		await fillIn('alice', 's3cret');
		await signIn().click();

		await expect.element(alert()).toHaveTextContent(messages.csrf_failed);
		await alert().getByRole('button', { name: 'Reload' }).click();
		expect(reload).toHaveBeenCalledOnce();
		await expect.element(username()).toHaveValue('alice');
	});

	it.each([
		['the server can’t be reached', networkError, messages.network],
		['the server fails', serverError, messages.server]
	])('keeps everything typed when %s', async (_, reply, text) => {
		const server = mockApi();
		server.on('post', LOGIN, reply);
		await mount();
		await fillIn('alice', 's3cret');
		await signIn().click();

		await expect.element(alert()).toHaveTextContent(text);
		await expect.element(username()).toHaveValue('alice');
		await expect.element(password()).toHaveValue('s3cret');
		focused(signIn());
		expect(goto).not.toHaveBeenCalled();
	});

	it('shows field errors from the server, if the checks here were bypassed', async () => {
		const server = mockApi();
		server.on('post', LOGIN, () =>
			problem(422, 'validation_error', {
				errors: [
					{
						loc: ['body', 'payload', 'username'],
						msg: 'String should have at least 1 character',
						type: 'string_too_short'
					}
				]
			})
		);
		await mount();
		await fillIn('alice', 's3cret');
		await signIn().click();

		await expect
			.element(username())
			.toHaveAccessibleDescription('String should have at least 1 character');
		focused(username());
		await expect.element(alert()).not.toBeInTheDocument();
	});

	it('sends one request for a double submit, and is busy meanwhile', async () => {
		const server = mockApi();
		const answer = deferred<CurrentUserOut>();
		server.on('post', LOGIN, answer.handler);
		await mount();
		await fillIn('alice', 's3cret');

		const button = signIn().element() as HTMLElement;
		button.click();
		await expect
			.element(page.getByRole('button', { name: 'Signing in…' }))
			.toHaveAttribute('aria-busy', 'true');
		button.click();
		await password().click();
		await userEvent.keyboard('{Enter}');
		answer.resolve(ok(alice));

		await vi.waitFor(() => expect(goto).toHaveBeenCalledOnce());
		expect(server.calls('post', LOGIN)).toHaveLength(1);
		expect(button.hasAttribute('disabled')).toBe(false);
	});
});
