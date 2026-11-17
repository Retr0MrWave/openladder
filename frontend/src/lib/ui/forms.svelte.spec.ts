import { tick } from 'svelte';
import { describe, expect, it } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import FormFixture from './fixtures/FormFixture.svelte';
import NumberInput from './NumberInput.svelte';
import PasswordInput from './PasswordInput.svelte';
import TextInput from './TextInput.svelte';

/** Props with a `value` a component can write back to, as `bind:value` does. */
function bound<T extends object>(initial: string, others: T) {
	const state = { value: initial };
	const props = Object.defineProperty({ ...others }, 'value', {
		configurable: true,
		enumerable: true,
		get: () => state.value,
		set: (next: string) => (state.value = next)
	}) as T & { value: string };
	return { state, props };
}

describe('Field', () => {
	const input = () => page.getByRole('textbox', { name: 'Username' });

	it('labels its control', async () => {
		await render(FormFixture);
		await expect.element(input()).toBeInTheDocument();
	});

	it('has no description or error state without a hint or errors', async () => {
		await render(FormFixture);
		await expect.element(input()).not.toHaveAttribute('aria-describedby');
		await expect.element(input()).not.toHaveAttribute('aria-invalid');
	});

	it('describes the control with the hint', async () => {
		await render(FormFixture, { props: { hint: 'Case-sensitive.' } });
		await expect.element(input()).toHaveAccessibleDescription('Case-sensitive.');
		await expect.element(input()).not.toHaveAttribute('aria-invalid');
	});

	it('marks the control invalid and lists every message, after the hint', async () => {
		await render(FormFixture, {
			props: { hint: 'Case-sensitive.', errors: ['Taken.', 'Too short.'] }
		});
		await expect.element(input()).toHaveAttribute('aria-invalid', 'true');
		await expect
			.element(input())
			.toHaveAccessibleDescription('Case-sensitive. Taken. Too short.');
		await expect.element(page.getByText('Taken.')).toBeVisible();
		await expect.element(page.getByText('Too short.')).toBeVisible();
	});

	it('follows errors as they come and go', async () => {
		const props = $state<{ errors: string[] }>({ errors: ['Taken.'] });
		await render(FormFixture, { props });
		await expect.element(input()).toHaveAttribute('aria-invalid', 'true');

		props.errors = [];
		await tick();

		await expect.element(input()).not.toHaveAttribute('aria-invalid');
		await expect.element(input()).not.toHaveAttribute('aria-describedby');
	});

	it('wires a select the same way', async () => {
		await render(FormFixture, {
			props: { kind: 'select', label: 'Game', errors: ['Pick one.'] }
		});
		const select = page.getByRole('combobox', { name: 'Game' });
		await expect.element(select).toHaveAttribute('aria-invalid', 'true');
		await expect.element(select).toHaveAccessibleDescription('Pick one.');
	});

	it('wires a password and a number input the same way', async () => {
		const { unmount } = await render(FormFixture, {
			props: { kind: 'number', label: 'Score', errors: ['Enter a number.'] }
		});
		await expect
			.element(page.getByRole('textbox', { name: 'Score' }))
			.toHaveAccessibleDescription('Enter a number.');
		await unmount();

		await render(FormFixture, {
			props: { kind: 'password', label: 'Password', errors: ['Too short.'] }
		});
		await expect
			.element(page.getByLabelText('Password', { exact: true }))
			.toHaveAccessibleDescription('Too short.');
	});
});

describe('TextInput', () => {
	it('binds its value and passes native attributes', async () => {
		const { state, props } = bound('al', { 'aria-label': 'Name' });
		await render(TextInput, { props });
		const input = page.getByRole('textbox', { name: 'Name' });
		await expect.element(input).toHaveValue('al');
		await input.fill('alice');
		expect(state.value).toBe('alice');
	});

	it('is never smaller than 16 px, so iOS does not zoom on focus', async () => {
		await render(TextInput, { props: { 'aria-label': 'Name' } });
		const size = getComputedStyle(page.getByRole('textbox').element()).fontSize;
		expect(Number.parseFloat(size)).toBeGreaterThanOrEqual(16);
	});

	it('keeps its own description next to the field wiring', async () => {
		await render(TextInput, { props: { 'aria-label': 'Name', 'aria-describedby': 'mine' } });
		await expect.element(page.getByRole('textbox')).toHaveAttribute('aria-describedby', 'mine');
	});
});

describe('PasswordInput', () => {
	const toggle = () => page.getByRole('button', { name: 'Show password' });
	const input = () => page.getByLabelText('Password', { exact: true });

	it('hides the password until asked', async () => {
		await render(FormFixture, {
			props: { kind: 'password', label: 'Password', value: 's3cret' }
		});
		await expect.element(input()).toHaveAttribute('type', 'password');
		await expect.element(toggle()).toHaveAttribute('aria-pressed', 'false');

		await toggle().click();
		await expect.element(input()).toHaveAttribute('type', 'text');
		await expect.element(input()).toHaveValue('s3cret');
		await expect.element(toggle()).toHaveAttribute('aria-pressed', 'true');

		await toggle().click();
		await expect.element(input()).toHaveAttribute('type', 'password');
	});

	it('passes native attributes, and the toggle never submits', async () => {
		await render(FormFixture, { props: { kind: 'password', label: 'Password' } });
		await expect.element(input()).toHaveAttribute('autocomplete', 'current-password');
		await expect.element(toggle()).toHaveAttribute('type', 'button');
	});

	it('takes a name for the toggle, for a form with two passwords', async () => {
		await render(PasswordInput, {
			props: { 'aria-label': 'Confirm password', toggleLabel: 'Show password confirmation' }
		});
		const named = page.getByRole('button', { name: 'Show password confirmation', exact: true });
		await expect.element(named).toHaveAttribute('aria-pressed', 'false');
		await expect
			.element(page.getByRole('button', { name: 'Show password', exact: true }))
			.not.toBeInTheDocument();

		await named.click();
		await expect
			.element(page.getByLabelText('Confirm password'))
			.toHaveAttribute('type', 'text');
	});

	it('binds its value while hidden and while shown', async () => {
		const { state, props } = bound('', { 'aria-label': 'Password' });
		await render(PasswordInput, { props });
		const field = page.getByLabelText('Password', { exact: true });
		await field.fill('one');
		expect(state.value).toBe('one');
		await toggle().click();
		await field.fill('two');
		expect(state.value).toBe('two');
	});
});

describe('NumberInput', () => {
	it('asks for digits without any native number behaviour', async () => {
		await render(NumberInput, { props: { 'aria-label': 'Score' } });
		const input = page.getByRole('textbox', { name: 'Score' });
		await expect.element(input).toHaveAttribute('type', 'text');
		await expect.element(input).toHaveAttribute('inputmode', 'numeric');
		await expect.element(input).toHaveAttribute('autocomplete', 'off');
		await expect.element(input).not.toHaveAttribute('pattern');
		await expect.element(input).not.toHaveAttribute('required');
	});

	it('keeps whatever is typed as a draft for the caller to validate', async () => {
		const { state, props } = bound('', { 'aria-label': 'Score' });
		await render(NumberInput, { props });
		await page.getByRole('textbox', { name: 'Score' }).click();
		await userEvent.keyboard('12a');
		expect(state.value).toBe('12a');
	});

	it('has a size for scores', async () => {
		await render(NumberInput, { props: { 'aria-label': 'Score', scale: 'score' } });
		const style = getComputedStyle(page.getByRole('textbox').element());
		expect(Number.parseFloat(style.fontSize)).toBe(48);
		expect(style.fontVariantNumeric).toBe('tabular-nums');
	});
});

describe('Select', () => {
	it('binds its value', async () => {
		const { state, props } = bound('a', { kind: 'select' as const, label: 'Game' });
		await render(FormFixture, { props });
		const select = page.getByRole('combobox', { name: 'Game' });
		await expect.element(select).toHaveValue('a');
		await select.selectOptions('Chess');
		expect(state.value).toBe('b');
	});
});
