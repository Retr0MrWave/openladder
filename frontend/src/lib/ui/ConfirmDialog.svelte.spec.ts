import { describe, expect, it, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import DialogFixture from './fixtures/DialogFixture.svelte';
import { settle } from './spec-helpers';

const opener = () => page.getByRole('button', { name: 'Open' });
const dialog = () => page.getByRole('dialog', { name: 'Reject 11 – 7?' });
const confirm = () => page.getByRole('button', { name: 'Reject' });
const cancel = () => page.getByRole('button', { name: 'Cancel' });
const isOpen = () => page.getByTestId('open');
const heading = () => page.getByRole('heading', { name: 'Match' });

describe('ConfirmDialog', () => {
	it('stays closed until asked', async () => {
		await render(DialogFixture, { props: { onconfirm: vi.fn() } });
		await expect.element(dialog()).not.toBeInTheDocument();
	});

	it('is a modal labelled by its title and described by its body', async () => {
		await render(DialogFixture, { props: { onconfirm: vi.fn() } });
		await opener().click();
		await expect.element(dialog()).toBeVisible();
		await expect
			.element(dialog())
			.toHaveAccessibleDescription('The score is cleared for everyone.');
		expect((dialog().element() as HTMLDialogElement).matches(':modal')).toBe(true);
	});

	it('starts on Cancel, the safe choice', async () => {
		await render(DialogFixture, { props: { onconfirm: vi.fn() } });
		await opener().click();
		await expect.element(cancel()).toHaveFocus();
	});

	it('closes on Cancel without confirming, and returns focus to the opener', async () => {
		const onconfirm = vi.fn();
		await render(DialogFixture, { props: { onconfirm } });
		await opener().click();
		await cancel().click();

		await expect.element(dialog()).not.toBeInTheDocument();
		await expect.element(isOpen()).toHaveTextContent('false');
		await expect.element(opener()).toHaveFocus();
		expect(onconfirm).not.toHaveBeenCalled();
	});

	it('closes on Escape, and the bound state follows', async () => {
		await render(DialogFixture, { props: { onconfirm: vi.fn() } });
		await opener().click();
		await userEvent.keyboard('{Escape}');

		await expect.element(dialog()).not.toBeInTheDocument();
		await expect.element(isOpen()).toHaveTextContent('false');
		await expect.element(opener()).toHaveFocus();
	});

	it('confirms once and closes', async () => {
		const onconfirm = vi.fn();
		await render(DialogFixture, { props: { onconfirm } });
		await opener().click();
		await confirm().click();

		await expect.element(dialog()).not.toBeInTheDocument();
		expect(onconfirm).toHaveBeenCalledOnce();
	});

	it('stays open and busy until an async confirm settles', async () => {
		let finish = () => {};
		const onconfirm = vi.fn(() => new Promise<void>((resolve) => (finish = resolve)));
		await render(DialogFixture, { props: { onconfirm } });
		await opener().click();
		await confirm().click();

		await expect.element(confirm()).toHaveAttribute('aria-busy', 'true');
		await expect.element(cancel()).toHaveAttribute('aria-disabled', 'true');

		await confirm().click({ force: true });
		await cancel().click({ force: true });
		await userEvent.keyboard('{Escape}');
		await settle();
		expect(onconfirm).toHaveBeenCalledOnce();
		await expect.element(dialog()).toBeVisible();

		finish();
		await expect.element(dialog()).not.toBeInTheDocument();
	});

	it('uses the destructive style for a danger tone', async () => {
		await render(DialogFixture, { props: { onconfirm: vi.fn(), tone: 'danger' } });
		await opener().click();
		await expect.element(confirm()).toHaveClass('bg-danger');
	});

	it('falls back to the page heading when the opener has gone', async () => {
		await render(DialogFixture, { props: { onconfirm: vi.fn(), swapOnConfirm: true } });
		await opener().click();
		await confirm().click();

		await expect.element(dialog()).not.toBeInTheDocument();
		await expect.element(opener()).not.toBeInTheDocument();
		await expect.element(heading()).toHaveFocus();
	});

	it('falls back to the page heading when returnFocus finds nothing', async () => {
		await render(DialogFixture, { props: { onconfirm: vi.fn(), returnFocus: 'missing' } });
		await opener().click();
		await cancel().click();
		await expect.element(heading()).toHaveFocus();
	});

	it('sends focus to returnFocus when given, whichever way it closes', async () => {
		await render(DialogFixture, { props: { onconfirm: vi.fn(), returnFocus: 'fallback' } });
		const fallback = page.getByRole('button', { name: 'Fallback' });

		await opener().click();
		await cancel().click();
		await expect.element(fallback).toHaveFocus();

		await opener().click();
		await userEvent.keyboard('{Escape}');
		await expect.element(fallback).toHaveFocus();

		await opener().click();
		await confirm().click();
		await expect.element(fallback).toHaveFocus();
	});
});
