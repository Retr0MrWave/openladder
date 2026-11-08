import { describe, expect, it, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import DropdownFixture from './fixtures/DropdownFixture.svelte';

const trigger = () => page.getByRole('button', { name: 'alice, account menu' });
const signOut = () => page.getByRole('button', { name: 'Sign out' });

describe('Dropdown', () => {
	it('starts closed', async () => {
		await render(DropdownFixture);
		await expect.element(trigger()).toHaveAttribute('aria-expanded', 'false');
		await expect.element(trigger()).not.toHaveAttribute('aria-controls');
		await expect.element(signOut()).not.toBeInTheDocument();
	});

	it('opens and closes from the trigger, and controls the panel', async () => {
		await render(DropdownFixture);
		await trigger().click();

		await expect.element(trigger()).toHaveAttribute('aria-expanded', 'true');
		const id = trigger().element().getAttribute('aria-controls') ?? '';
		expect(document.getElementById(id)?.textContent).toContain('Signed in as alice');

		await trigger().click();
		await expect.element(signOut()).not.toBeInTheDocument();
	});

	it('is not a menu: its items keep their own roles, in tab order', async () => {
		await render(DropdownFixture);
		await trigger().click();
		await expect.element(page.getByRole('menu')).not.toBeInTheDocument();

		await userEvent.tab();
		await expect.element(page.getByRole('link', { name: 'Stats' })).toHaveFocus();
		await userEvent.tab();
		await expect.element(signOut()).toHaveFocus();
	});

	it('closes on Escape and focuses the trigger', async () => {
		await render(DropdownFixture);
		await trigger().click();
		await userEvent.tab();
		await userEvent.keyboard('{Escape}');

		await expect.element(signOut()).not.toBeInTheDocument();
		await expect.element(trigger()).toHaveFocus();
	});

	it('closes on a pointer press outside', async () => {
		await render(DropdownFixture);
		await trigger().click();
		// Its left end: the panel covers the right of the page
		await page.getByText('Outside').click({ position: { x: 5, y: 5 } });
		await expect.element(signOut()).not.toBeInTheDocument();
	});

	it('stays open for a press inside', async () => {
		await render(DropdownFixture);
		await trigger().click();
		await page.getByText('Signed in as alice').click();
		await expect.element(signOut()).toBeVisible();
	});

	it('closes when focus leaves it', async () => {
		await render(DropdownFixture);
		await trigger().click();
		await userEvent.tab();
		await userEvent.tab();
		await userEvent.tab();

		await expect.element(page.getByRole('button', { name: 'After' })).toHaveFocus();
		await expect.element(signOut()).not.toBeInTheDocument();
	});

	it('gives its items a close that returns to the trigger', async () => {
		const onsignout = vi.fn();
		await render(DropdownFixture, { props: { onsignout } });
		await trigger().click();
		await signOut().click();

		expect(onsignout).toHaveBeenCalledOnce();
		await expect.element(signOut()).not.toBeInTheDocument();
		await expect.element(trigger()).toHaveFocus();
	});

	it('leaves other keys and clicks alone while closed', async () => {
		await render(DropdownFixture);
		const after = page.getByRole('button', { name: 'After' });
		await after.click();
		await userEvent.keyboard('{Escape}');
		await expect.element(after).toHaveFocus();
	});
});
