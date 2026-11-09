import { tick } from 'svelte';
import { describe, expect, it } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import PasswordChecklist from './PasswordChecklist.svelte';

const items = () => page.getByRole('listitem');

describe('PasswordChecklist', () => {
	it('lists every rule, none met yet', async () => {
		await render(PasswordChecklist, { password: '', id: 'rules' });

		expect(items().elements()).toHaveLength(3);
		await expect.element(items().nth(0)).toHaveTextContent('At least 8 characters (not yet).');
		await expect.element(items().nth(1)).toHaveTextContent('Contains a number (not yet).');
		await expect
			.element(items().nth(2))
			.toHaveTextContent('Contains a capital letter (not yet).');
	});

	it('ticks each rule as the password meets it', async () => {
		const props = $state({ password: 'tennis', id: 'rules' });
		await render(PasswordChecklist, props);
		await expect.element(items().nth(1)).toHaveTextContent('Contains a number (not yet).');

		props.password = 'tennis4';
		await tick();
		await expect.element(items().nth(1)).toHaveTextContent('Contains a number (done).');
		await expect.element(items().nth(0)).toHaveTextContent('At least 8 characters (not yet).');

		props.password = 'Tennis4ever';
		await tick();
		for (const item of items().all())
			await expect.element(item).toHaveTextContent(/ \(done\)\.$/);
	});

	it('never shows the state by colour alone', async () => {
		await render(PasswordChecklist, { password: 'Tennis', id: 'rules' });
		// Met and unmet rules have different icons, not just different colours
		const icon = (n: number) => items().nth(n).element().querySelector('svg')?.outerHTML;
		expect(icon(0)).not.toBe(icon(2));
	});

	it('can describe a field, and stays quiet while the user types', async () => {
		await render(PasswordChecklist, { password: '', id: 'rules' });
		const list = page.getByRole('list');
		await expect.element(list).toHaveAttribute('id', 'rules');
		await expect.element(list).toHaveAttribute('aria-live', 'off');
	});
});
