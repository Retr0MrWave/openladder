import { afterEach, describe, expect, it, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import type { CurrentUserOut, FieldErrorOut } from '#lib/api/client.ts';
import { messages } from '#lib/api/messages.ts';
import { session } from '#lib/stores/session.svelte.ts';
import { deferred, mockApi, networkError, ok, problem } from '#lib/testing/api.ts';
import { goto } from '#lib/testing/app-navigation.ts';
import { aCurrentUser } from '#lib/testing/fixtures.ts';
import { toasts } from '#lib/ui/toast.svelte.ts';
import RegisterForm from './RegisterForm.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

const REGISTER = '/api/v1/auth/register';
const HINT = 'Letters, digits and @ . + - _ only. Case-sensitive.';

const erin = aCurrentUser({ id: 5, username: 'erin' });

const username = () => page.getByRole('textbox', { name: 'Username' });
const password = () => page.getByLabelText('Password', { exact: true });
const confirm = () => page.getByLabelText('Confirm password', { exact: true });
const create = () => page.getByRole('button', { name: 'Create account' });
const alert = () => page.getByRole('alert');
const rules = () => page.getByRole('list').filter({ hasText: 'At least 8 characters' });

function mount(next: string | null = null) {
	const signedIn = vi.spyOn(session, 'signedIn');
	const result = render(RegisterForm, { next });
	return { signedIn, result };
}

async function fillIn(name: string, secret: string, again = secret) {
	await username().fill(name);
	await password().fill(secret);
	await confirm().fill(again);
}

const focused = (locator: ReturnType<typeof username>) =>
	expect(document.activeElement).toBe(locator.element());

const fieldError = (field: 'username' | 'password', msg: string, type: string): FieldErrorOut => ({
	loc: ['body', 'payload', field],
	msg,
	type
});

afterEach(() => {
	session.signedOut();
	toasts.clear();
	vi.restoreAllMocks();
	vi.clearAllMocks();
});

describe('RegisterForm', () => {
	it('labels its fields for people and password managers', async () => {
		await mount();

		await expect.element(username()).toHaveAttribute('autocomplete', 'username');
		await expect.element(username()).toHaveAttribute('autocapitalize', 'none');
		await expect.element(username()).toHaveAttribute('spellcheck', 'false');
		await expect.element(username()).toHaveAttribute('maxlength', '150');
		await expect.element(username()).toHaveAccessibleDescription(HINT);
		await expect.element(password()).toHaveAttribute('autocomplete', 'new-password');
		await expect.element(confirm()).toHaveAttribute('autocomplete', 'new-password');
		await expect.element(create()).toHaveAttribute('type', 'submit');
		expect(document.querySelector('form')?.noValidate).toBe(true);
	});

	it('names each show-password toggle after its field', async () => {
		await mount();
		const showPassword = page.getByRole('button', { name: 'Show password', exact: true });
		const showConfirmation = page.getByRole('button', {
			name: 'Show password confirmation',
			exact: true
		});

		await showConfirmation.click();
		await expect.element(confirm()).toHaveAttribute('type', 'text');
		await expect.element(password()).toHaveAttribute('type', 'password');

		await showPassword.click();
		await expect.element(password()).toHaveAttribute('type', 'text');
	});

	it('describes the password with the checklist', async () => {
		await mount();
		await expect
			.element(password())
			.toHaveAccessibleDescription(
				'At least 8 characters (not yet). Contains a number (not yet). Contains a capital letter (not yet).'
			);
	});

	it('ticks the checklist while the user types', async () => {
		await mount();
		await expect.element(rules()).toHaveTextContent(/At least 8 characters \(not yet\)/);

		await password().fill('tennis4ever');
		await expect.element(rules()).toHaveTextContent(/At least 8 characters \(done\)/);
		await expect.element(rules()).toHaveTextContent(/Contains a number \(done\)/);
		await expect.element(rules()).toHaveTextContent(/Contains a capital letter \(not yet\)/);
		await expect.element(password()).toHaveAccessibleDescription(/a number \(done\)\./);
	});

	it('asks for every field without a request', async () => {
		const server = mockApi();
		await mount();
		await username().fill('  ');
		await create().click();

		await expect.element(username()).toHaveAccessibleDescription(`${HINT} Enter a username`);
		await expect.element(password()).toHaveAccessibleDescription(/Enter a password$/);
		await expect.element(confirm()).toHaveAccessibleDescription('Enter the password again');
		focused(username());
		expect(server.calls('post')).toHaveLength(0);
	});

	it('blocks the request when the passwords don’t match', async () => {
		const server = mockApi();
		await mount();
		await fillIn('erin', 'Tennis4ever', 'Tennis4evr');
		await create().click();

		await expect.element(confirm()).toHaveAttribute('aria-invalid', 'true');
		await expect.element(confirm()).toHaveAccessibleDescription("Passwords don't match");
		await expect.element(password()).not.toHaveAttribute('aria-invalid');
		focused(confirm());
		expect(server.calls('post')).toHaveLength(0);
	});

	it('clears the mismatch once either password changes', async () => {
		mockApi();
		await mount();
		await fillIn('erin', 'Tennis4ever', 'Tennis4evr');
		await create().click();
		await expect.element(confirm()).toHaveAttribute('aria-invalid', 'true');

		await password().fill('Tennis4evr');
		await expect.element(confirm()).not.toHaveAttribute('aria-invalid');
	});

	it('creates the account, welcomes the user and goes where they were heading', async () => {
		const server = mockApi();
		server.on('post', REGISTER, () => ok(erin, 201));
		const { signedIn } = await mount('/play');
		await fillIn(' erin ', ' Tennis4ever ');
		await create().click();

		await vi.waitFor(() => expect(goto).toHaveBeenCalledWith('/play', { replace: true }));
		// The password is sent once, as typed: the confirmation is checked here
		expect(server.calls('post', REGISTER)[0].body).toEqual({
			username: 'erin',
			password: ' Tennis4ever '
		});
		expect(signedIn).toHaveBeenCalledWith(erin);
		expect(toasts.items.map(({ message, tone }) => ({ message, tone }))).toEqual([
			{ message: 'Welcome to OpenLadder, erin!', tone: 'success' }
		]);
	});

	it.each([
		[null, '/'],
		['//evil.example', '/'],
		['/register', '/']
	])('goes home for next=%s', async (next, destination) => {
		const server = mockApi();
		server.on('post', REGISTER, () => ok(erin, 201));
		await mount(next);
		await fillIn('erin', 'Tennis4ever');
		await create().click();

		await vi.waitFor(() => expect(goto).toHaveBeenCalledWith(destination, { replace: true }));
	});

	it('shows every server error under its field, and focuses the first', async () => {
		const server = mockApi();
		server.on('post', REGISTER, () =>
			problem(422, 'validation_error', {
				errors: [
					fieldError('username', 'A user with that username already exists.', 'unique'),
					fieldError(
						'password',
						'This password is too similar to the username.',
						'password_too_similar'
					),
					fieldError('password', 'This password is too common.', 'password_too_common')
				]
			})
		);
		const { signedIn } = await mount();
		await fillIn('Erin', 'Erin12345');
		await create().click();

		await expect.element(username()).toHaveAttribute('aria-invalid', 'true');
		await expect
			.element(username())
			.toHaveAccessibleDescription(`${HINT} A user with that username already exists.`);
		await expect.element(password()).toHaveAttribute('aria-invalid', 'true');
		await expect
			.element(password())
			.toHaveAccessibleDescription(
				/\(done\)\. This password is too similar to the username\. This password is too common\.$/
			);
		await expect.element(confirm()).not.toHaveAttribute('aria-invalid');
		focused(username());
		// Field errors aren't repeated at the top
		await expect.element(alert()).not.toBeInTheDocument();
		expect(signedIn).not.toHaveBeenCalled();
		expect(goto).not.toHaveBeenCalled();
	});

	it('focuses the password when only the password was refused', async () => {
		const server = mockApi();
		server.on('post', REGISTER, () =>
			problem(422, 'validation_error', {
				errors: [
					fieldError('password', 'This password is too common.', 'password_too_common')
				]
			})
		);
		await mount();
		await fillIn('erin', 'Password1');
		await create().click();

		await expect.element(password()).toHaveAttribute('aria-invalid', 'true');
		focused(password());
		await expect.element(username()).toHaveValue('erin');
		await expect.element(password()).toHaveValue('Password1');
	});

	it('clears server errors once their field changes', async () => {
		const server = mockApi();
		server.on('post', REGISTER, () =>
			problem(422, 'validation_error', {
				errors: [
					fieldError('username', 'A user with that username already exists.', 'unique'),
					fieldError('password', 'This password is too common.', 'password_too_common')
				]
			})
		);
		await mount();
		await fillIn('erin', 'Password1');
		await create().click();
		await expect.element(password()).toHaveAttribute('aria-invalid', 'true');

		await password().fill('Tennis4ever');
		await expect.element(password()).not.toHaveAttribute('aria-invalid');
		await expect.element(username()).toHaveAttribute('aria-invalid', 'true');

		await username().fill('erin2');
		await expect.element(username()).not.toHaveAttribute('aria-invalid');
	});

	it('shows an error about the whole form in the alert', async () => {
		const server = mockApi();
		server.on('post', REGISTER, () =>
			problem(422, 'validation_error', {
				errors: [{ loc: ['body', 'payload'], msg: 'Something is off.', type: 'invalid' }]
			})
		);
		await mount();
		await fillIn('erin', 'Tennis4ever');
		await create().click();

		await expect.element(alert()).toHaveTextContent('Something is off.');
		await expect.element(username()).not.toHaveAttribute('aria-invalid');
		await expect.element(password()).not.toHaveAttribute('aria-invalid');
	});

	it('keeps everything typed when the server can’t be reached', async () => {
		const server = mockApi();
		server.on('post', REGISTER, () => networkError());
		await mount();
		await fillIn('erin', 'Tennis4ever');
		await create().click();

		await expect.element(alert()).toHaveTextContent(messages.network);
		await expect.element(username()).toHaveValue('erin');
		await expect.element(password()).toHaveValue('Tennis4ever');
		await expect.element(confirm()).toHaveValue('Tennis4ever');
		expect(toasts.items).toHaveLength(0);
	});

	it('offers a reload when the CSRF token keeps failing', async () => {
		const server = mockApi();
		server.on('post', REGISTER, () => problem(403, 'csrf_failed'));
		await mount();
		await fillIn('erin', 'Tennis4ever');
		await create().click();

		await expect.element(alert()).toHaveTextContent(messages.csrf_failed);
		await expect.element(alert().getByRole('button', { name: 'Reload' })).toBeVisible();
	});

	it('sends one request for a double submit, and is busy meanwhile', async () => {
		const server = mockApi();
		const answer = deferred<CurrentUserOut>();
		server.on('post', REGISTER, answer.handler);
		await mount();
		await fillIn('erin', 'Tennis4ever');

		const button = create().element() as HTMLElement;
		button.click();
		await expect
			.element(page.getByRole('button', { name: 'Creating account…' }))
			.toHaveAttribute('aria-busy', 'true');
		button.click();
		answer.resolve(ok(erin, 201));

		await vi.waitFor(() => expect(goto).toHaveBeenCalledOnce());
		expect(server.calls('post', REGISTER)).toHaveLength(1);
	});
});
