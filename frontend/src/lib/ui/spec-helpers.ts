/** What the UI kit's specs share. Test-only: app code never imports this. */
import { createRawSnippet, type Snippet } from 'svelte';
import type { Locator } from 'vitest/browser';

/** A snippet for a `children` prop that renders `text`. */
export function text(text: string): Snippet {
	return createRawSnippet(() => ({ render: () => `<span>${text}</span>` }));
}

/** `count` real macrotasks, for browser work that follows a click (a dialog's `close` event). */
export async function settle(count = 2): Promise<void> {
	for (let i = 0; i < count; i++) await new Promise((resolve) => setTimeout(resolve));
}

/** The element around the one `locator` finds, such as the badge around a snippet's text. */
export function parent(locator: Locator): HTMLElement {
	const element = locator.element().parentElement;
	if (!element) throw new Error('The element has no parent');
	return element;
}
