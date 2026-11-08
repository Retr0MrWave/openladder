import Search from '@lucide/svelte/icons/search';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import Alert from './Alert.svelte';
import Badge from './Badge.svelte';
import Card from './Card.svelte';
import EmptyState from './EmptyState.svelte';
import IconButton from './IconButton.svelte';
import LinkCard from './LinkCard.svelte';
import Pagination from './Pagination.svelte';
import Skeleton from './Skeleton.svelte';
import { parent, text } from './spec-helpers';
import Spinner from './Spinner.svelte';

describe('IconButton', () => {
	const button = () => page.getByRole('button', { name: 'Rename your team' });

	it('names the button and hides the icon', async () => {
		await render(IconButton, { props: { label: 'Rename your team', icon: Search } });
		await expect.element(button()).toBeInTheDocument();
		const icon = button().element().querySelector('svg');
		expect(icon?.getAttribute('aria-hidden')).toBe('true');
	});

	it('is a 44 px square', async () => {
		await render(IconButton, { props: { label: 'Rename your team', icon: Search } });
		const box = button().element().getBoundingClientRect();
		expect(box.width).toBe(44);
		expect(box.height).toBe(44);
	});

	it('behaves like a button', async () => {
		const onclick = vi.fn();
		await render(IconButton, { props: { label: 'Rename your team', icon: Search, onclick } });
		await button().click();
		expect(onclick).toHaveBeenCalledOnce();
	});
});

describe('Card', () => {
	it('renders its content and passes attributes', async () => {
		await render(Card, { props: { children: text('Stats'), 'data-testid': 'card' } });
		await expect.element(page.getByTestId('card')).toHaveTextContent('Stats');
	});
});

describe('LinkCard', () => {
	it('is one link around its content', async () => {
		await render(LinkCard, { props: { href: '/stats/1', children: text('Tennis') } });
		const link = page.getByRole('link', { name: 'Tennis' });
		await expect.element(link).toHaveAttribute('href', '/stats/1');
		expect(document.querySelectorAll('a')).toHaveLength(1);
	});
});

describe('Badge', () => {
	it.each([
		['neutral', 'bg-surface-2'],
		['accent', 'bg-accent-soft'],
		['success', 'bg-success-soft'],
		['warning', 'bg-warning-soft'],
		['danger', 'bg-danger-soft']
	] as const)('has a %s tone', async (tone, classes) => {
		await render(Badge, { props: { tone, children: text('You') } });
		await expect.element(parent(page.getByText('You'))).toHaveClass(classes);
	});

	it('is neutral by default', async () => {
		await render(Badge, { props: { children: text('You') } });
		await expect.element(parent(page.getByText('You'))).toHaveClass('bg-surface-2');
	});
});

describe('Alert', () => {
	it('is an alert for an error', async () => {
		await render(Alert, { props: { tone: 'danger', children: text('It failed.') } });
		await expect.element(page.getByRole('alert')).toHaveTextContent('It failed.');
	});

	it.each(['neutral', 'accent', 'success', 'warning'] as const)(
		'is a status for a %s message',
		async (tone) => {
			await render(Alert, { props: { tone, children: text('Note.') } });
			await expect.element(page.getByRole('status')).toHaveTextContent('Note.');
		}
	);

	it('has an icon, so colour is not the only sign', async () => {
		await render(Alert, { props: { tone: 'warning', children: text('Note.') } });
		expect(page.getByRole('status').element().querySelector('svg')).not.toBeNull();
	});

	it('shows a title and an action', async () => {
		await render(Alert, {
			props: {
				tone: 'danger',
				title: 'Session problem',
				children: text('Reload the page.'),
				action: text('Reload')
			}
		});
		await expect.element(page.getByRole('alert')).toHaveTextContent('Session problem');
		await expect.element(page.getByRole('alert')).toHaveTextContent('Reload');
	});
});

describe('Pagination', () => {
	const href = (page: number) => `/history?page=${page}`;
	const previous = () => page.getByRole('link', { name: 'Previous' });
	const next = () => page.getByRole('link', { name: 'Next' });

	it('links both ways from a middle page', async () => {
		await render(Pagination, { props: { page: 2, numPages: 5, href } });
		await expect.element(previous()).toHaveAttribute('href', '/history?page=1');
		await expect.element(previous()).toHaveAttribute('rel', 'prev');
		await expect.element(next()).toHaveAttribute('href', '/history?page=3');
		await expect.element(next()).toHaveAttribute('rel', 'next');
	});

	it('marks the current page', async () => {
		await render(Pagination, { props: { page: 2, numPages: 5, href } });
		const current = page.getByText('Page 2 of 5');
		await expect.element(current).toHaveAttribute('aria-current', 'page');
	});

	it('names its landmark', async () => {
		await render(Pagination, { props: { page: 2, numPages: 5, href } });
		await expect.element(page.getByRole('navigation', { name: 'Pagination' })).toBeVisible();
	});

	it('has no link before the first page', async () => {
		await render(Pagination, { props: { page: 1, numPages: 5, href } });
		await expect.element(previous()).not.toBeInTheDocument();
		await expect.element(page.getByText('Previous')).toBeVisible();
		await expect.element(next()).toBeVisible();
	});

	it('has no link after the last page', async () => {
		await render(Pagination, { props: { page: 5, numPages: 5, href } });
		await expect.element(next()).not.toBeInTheDocument();
		await expect.element(page.getByText('Next')).toBeVisible();
		await expect.element(previous()).toBeVisible();
	});

	it('leads back to the last page from a page past the end', async () => {
		await render(Pagination, { props: { page: 7, numPages: 5, href } });
		await expect.element(previous()).toHaveAttribute('href', '/history?page=5');
		await expect.element(next()).not.toBeInTheDocument();
	});

	it.each([0, 1])('shows nothing for %d pages', async (numPages) => {
		await render(Pagination, { props: { page: 1, numPages, href } });
		await expect.element(page.getByRole('navigation')).not.toBeInTheDocument();
	});
});

describe('at 200 % text on a 320 px phone', () => {
	beforeEach(async () => {
		await page.viewport(320, 640);
		document.documentElement.style.fontSize = '200%';
	});
	afterEach(() => {
		document.documentElement.style.removeProperty('font-size');
	});

	const fits = (element: Element) => {
		expect(element.getBoundingClientRect().right).toBeLessThanOrEqual(320);
		expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(320);
	};

	it('a LinkCard in a grid wraps a long name instead of scrolling sideways', async () => {
		const grid = document.body.appendChild(document.createElement('div'));
		grid.style.display = 'grid';
		await render(LinkCard, {
			target: grid,
			props: { href: '/stats/1', children: text('Championship') }
		});
		fits(page.getByRole('link').element());
		grid.remove();
	});

	it('Pagination wraps onto a second line', async () => {
		await render(Pagination, { props: { page: 2, numPages: 5, href: (n) => `/?page=${n}` } });
		fits(page.getByRole('link', { name: 'Next' }).element());
		fits(page.getByRole('link', { name: 'Previous' }).element());
	});
});

describe('Skeleton', () => {
	it('is hidden from screen readers and appears late', async () => {
		await render(Skeleton, { props: { class: 'h-40 w-full' } });
		const skeleton = document.querySelector<HTMLElement>('[aria-hidden="true"]');
		expect(skeleton).not.toBeNull();
		expect(skeleton?.getBoundingClientRect().height).toBe(160);
		const style = getComputedStyle(skeleton as HTMLElement);
		expect(style.animationDelay).toBe('0.15s');
		expect(style.animationFillMode).toBe('both');
	});
});

describe('Spinner', () => {
	it('has a label for screen readers', async () => {
		await render(Spinner, { props: { label: 'Loading matches' } });
		await expect.element(page.getByText('Loading matches')).toHaveClass('sr-only');
	});

	it('says Loading by default', async () => {
		await render(Spinner);
		await expect.element(page.getByText('Loading')).toBeInTheDocument();
	});

	it('can stay silent inside something that already says it', async () => {
		await render(Spinner, { props: { label: '' } });
		expect(document.querySelector('.sr-only')).toBeNull();
	});
});

describe('EmptyState', () => {
	it('shows its icon, title, detail and action', async () => {
		await render(EmptyState, {
			props: {
				icon: Search,
				title: 'No matches yet.',
				children: text('Your matches will show up here.'),
				action: text('Find a match')
			}
		});
		await expect.element(page.getByText('No matches yet.')).toBeVisible();
		await expect.element(page.getByText('Your matches will show up here.')).toBeVisible();
		await expect.element(page.getByText('Find a match')).toBeVisible();
		expect(document.querySelector('svg')).not.toBeNull();
	});

	it('needs only a title', async () => {
		await render(EmptyState, { props: { icon: Search, title: 'No matches yet.' } });
		await expect.element(page.getByText('No matches yet.')).toBeVisible();
	});
});
