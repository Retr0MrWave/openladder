import { tick } from 'svelte';
import { describe, expect, it, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import Button from './Button.svelte';
import { text } from './spec-helpers';

const save = () => page.getByRole('button', { name: 'Save' });

describe('Button', () => {
	it('is a plain button by default, so it never submits a form by accident', async () => {
		await render(Button, { props: { children: text('Save') } });
		await expect.element(save()).toHaveAttribute('type', 'button');
	});

	it('passes native attributes and calls onclick', async () => {
		const onclick = vi.fn();
		await render(Button, { props: { children: text('Save'), onclick, title: 'Saves it' } });
		await save().click();
		expect(onclick).toHaveBeenCalledOnce();
		await expect.element(save()).toHaveAttribute('title', 'Saves it');
	});

	it('renders a link for href', async () => {
		await render(Button, {
			props: { children: text('Open'), href: '/matches/3', rel: 'next' }
		});
		const link = page.getByRole('link', { name: 'Open' });
		await expect.element(link).toHaveAttribute('href', '/matches/3');
		await expect.element(link).toHaveAttribute('rel', 'next');
	});

	it('is at least 44 px tall, and 48 px for a primary action', async () => {
		const { unmount } = await render(Button, { props: { children: text('Save') } });
		expect(save().element().getBoundingClientRect().height).toBeGreaterThanOrEqual(44);
		await unmount();

		await render(Button, { props: { children: text('Save'), size: 'lg' } });
		expect(save().element().getBoundingClientRect().height).toBeGreaterThanOrEqual(48);
	});

	describe('loading', () => {
		it('is busy and keeps its name, and never renders the native disabled', async () => {
			await render(Button, { props: { children: text('Save'), loading: true } });
			await expect.element(save()).toHaveAttribute('aria-busy', 'true');
			await expect.element(save()).toHaveAttribute('aria-disabled', 'true');
			expect(save().element().hasAttribute('disabled')).toBe(false);
		});

		it('swallows clicks', async () => {
			const onclick = vi.fn();
			await render(Button, { props: { children: text('Save'), onclick, loading: true } });
			await save().click({ force: true });
			expect(onclick).not.toHaveBeenCalled();
		});

		it('swallows a submit, by click and by Enter in a field', async () => {
			const onsubmit = vi.fn((event: Event) => event.preventDefault());
			const form = document.createElement('form');
			form.addEventListener('submit', onsubmit);
			const input = document.createElement('input');
			input.setAttribute('aria-label', 'Name');
			form.append(input);
			document.body.append(form);

			await render(Button, {
				target: form,
				props: { children: text('Save'), type: 'submit', loading: true }
			});
			await save().click({ force: true });
			await page.getByRole('textbox', { name: 'Name' }).click();
			await userEvent.keyboard('{Enter}');
			expect(onsubmit).not.toHaveBeenCalled();
			form.remove();
		});

		it('keeps focus and its width when it starts', async () => {
			const props = $state({ children: text('Save'), loading: false });
			await render(Button, { props });
			const button = save().element() as HTMLElement;
			button.focus();
			const width = button.getBoundingClientRect().width;

			props.loading = true;
			await tick();

			expect(document.activeElement).toBe(button);
			expect(button.getBoundingClientRect().width).toBe(width);
		});

		it('shows a progressive label instead of the normal one', async () => {
			await render(Button, {
				props: { children: text('Find match'), loading: true, loadingLabel: 'Joining…' }
			});
			await expect
				.element(page.getByRole('button', { name: 'Joining…' }))
				.toBeInTheDocument();
			await expect
				.element(page.getByRole('button', { name: 'Find match' }))
				.not.toBeInTheDocument();
		});

		it('swallows clicks on a link too', async () => {
			const onclick = vi.fn();
			await render(Button, {
				props: { children: text('Open'), href: '#open', onclick, loading: true }
			});
			await page.getByRole('link', { name: 'Open' }).click({ force: true });
			expect(onclick).not.toHaveBeenCalled();
			expect(location.hash).toBe('');
		});
	});

	describe('unavailable', () => {
		const reason = "You're offline";

		it('explains why, linked to the button', async () => {
			await render(Button, { props: { children: text('Save'), unavailable: reason } });
			await expect.element(save()).toHaveAttribute('aria-disabled', 'true');
			await expect.element(save()).toHaveAccessibleDescription(reason);
			await expect.element(page.getByText(reason)).toBeVisible();
		});

		it('swallows clicks and stays focusable', async () => {
			const onclick = vi.fn();
			await render(Button, {
				props: { children: text('Save'), onclick, unavailable: reason }
			});
			await save().click({ force: true });
			expect(onclick).not.toHaveBeenCalled();
			expect(document.activeElement).toBe(save().element());
		});

		it('keeps the same element when it comes and goes, so focus stays', async () => {
			const props = $state<{ children: ReturnType<typeof text>; unavailable?: string }>({
				children: text('Save')
			});
			await render(Button, { props });
			const button = save().element() as HTMLElement;
			button.focus();

			props.unavailable = reason;
			await tick();

			expect(save().element()).toBe(button);
			expect(document.activeElement).toBe(button);
		});

		it('adds to a description the caller gave', async () => {
			await render(Button, {
				props: { children: text('Save'), unavailable: reason, 'aria-describedby': 'other' }
			});
			const ids = save().element().getAttribute('aria-describedby')?.split(' ');
			expect(ids).toHaveLength(2);
			expect(ids).toContain('other');
		});
	});

	it('honours a plain aria-disabled, for an action that conflicts with a running one', async () => {
		const onclick = vi.fn();
		await render(Button, {
			props: { children: text('Save'), onclick, 'aria-disabled': true }
		});
		await save().click({ force: true });
		expect(onclick).not.toHaveBeenCalled();
		await expect.element(save()).toHaveAttribute('aria-disabled', 'true');
	});

	it('hands its element to the caller', async () => {
		let ref: HTMLElement | null = null;
		await render(Button, {
			props: {
				children: text('Save'),
				get ref() {
					return ref;
				},
				set ref(element) {
					ref = element;
				}
			}
		});
		expect(ref).toBe(save().element());
	});
});
