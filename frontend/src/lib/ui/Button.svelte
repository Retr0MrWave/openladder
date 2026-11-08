<script lang="ts" module>
	export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'success' | 'danger';
	export type ButtonSize = 'md' | 'lg' | 'icon';

	const VARIANTS: Record<ButtonVariant, string> = {
		primary: 'bg-accent text-on-accent',
		secondary: 'border border-control bg-surface text-ink',
		ghost: 'text-ink',
		success: 'bg-success text-on-success',
		danger: 'bg-danger text-on-danger'
	};

	const SIZES: Record<ButtonSize, string> = {
		md: 'min-h-11 px-4 py-2',
		lg: 'min-h-12 w-full px-6 py-2 md:w-auto',
		icon: 'size-11'
	};
</script>

<script lang="ts">
	import type { Snippet } from 'svelte';
	import type {
		HTMLAnchorAttributes,
		HTMLAttributes,
		HTMLButtonAttributes,
		MouseEventHandler
	} from 'svelte/elements';
	import Spinner from './Spinner.svelte';

	type Props = Omit<HTMLAttributes<HTMLElement>, 'children'> &
		Pick<HTMLButtonAttributes, 'type' | 'name' | 'value' | 'form'> &
		Pick<HTMLAnchorAttributes, 'rel' | 'target' | 'download'> & {
			variant?: ButtonVariant;
			size?: ButtonSize;
			/** Renders a link. Pass a resolved path, such as an `href.*()` value. */
			href?: string;
			/** An action is running: shows a spinner, keeps the width and ignores clicks and submits. */
			loading?: boolean;
			/** Replaces the label while `loading`, such as "Joining…". */
			loadingLabel?: string;
			/** Why this can't be used right now. Shown under it, and the button ignores clicks. */
			unavailable?: string;
			ref?: HTMLElement | null;
			children: Snippet;
		};

	let {
		variant = 'secondary',
		size = 'md',
		href,
		loading = false,
		loadingLabel,
		unavailable,
		ref = $bindable(null),
		type = 'button',
		class: className,
		onclick,
		'aria-describedby': describedBy,
		'aria-disabled': ariaDisabled,
		children,
		...rest
	}: Props = $props();

	const uid = $props.id();

	// Never the native `disabled`: Chromium drops focus to <body> when a focused control gets it
	const ignored = $derived(
		loading || Boolean(unavailable) || ariaDisabled === true || ariaDisabled === 'true'
	);

	const wired = $derived({
		'aria-busy': loading ? ('true' as const) : undefined,
		'aria-disabled': ignored ? ('true' as const) : undefined,
		'aria-describedby': unavailable
			? [describedBy, uid].filter(Boolean).join(' ')
			: describedBy,
		class: [
			'inline-grid place-items-center rounded-lg font-semibold transition-opacity duration-150',
			'not-aria-disabled:hover:opacity-90 not-aria-disabled:active:opacity-80',
			'aria-disabled:cursor-not-allowed aria-disabled:opacity-60',
			VARIANTS[variant],
			SIZES[size],
			className
		]
	});

	const click: MouseEventHandler<HTMLElement> = (event) => {
		if (ignored) event.preventDefault();
		else onclick?.(event);
	};
</script>

{#snippet content()}
	<!-- Both labels share one grid cell, so the wider one sets the width whichever is showing -->
	<span
		class={[
			'col-start-1 row-start-1 inline-flex items-center justify-center gap-2',
			loading && 'opacity-0'
		]}
		aria-hidden={loading && loadingLabel ? 'true' : undefined}
	>
		{@render children()}
	</span>
	{#if loading}
		<span class="col-start-1 row-start-1 inline-flex items-center justify-center gap-2">
			<Spinner label="" />
			{loadingLabel}
		</span>
	{/if}
{/snippet}

{#if href}
	<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- the caller resolved it -->
	<a bind:this={ref} {href} {...rest} {...wired} onclick={click}>{@render content()}</a>
{:else}
	<button bind:this={ref} {type} {...rest} {...wired} onclick={click}>{@render content()}</button>
{/if}

{#if unavailable}
	<span id={uid} class="mt-1 block basis-full text-sm text-ink-muted">{unavailable}</span>
{/if}
