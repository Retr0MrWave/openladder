<script lang="ts">
	import { resolve } from '$app/paths';
	import History from '@lucide/svelte/icons/history';
	import Pencil from '@lucide/svelte/icons/pencil';
	import Alert from '#lib/ui/Alert.svelte';
	import Badge from '#lib/ui/Badge.svelte';
	import Button from '#lib/ui/Button.svelte';
	import Card from '#lib/ui/Card.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Dropdown from '#lib/ui/Dropdown.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import Field from '#lib/ui/Field.svelte';
	import GameIcon from '#lib/ui/GameIcon.svelte';
	import IconButton from '#lib/ui/IconButton.svelte';
	import LinkCard from '#lib/ui/LinkCard.svelte';
	import NumberInput from '#lib/ui/NumberInput.svelte';
	import Pagination from '#lib/ui/Pagination.svelte';
	import PasswordInput from '#lib/ui/PasswordInput.svelte';
	import RankBadge from '#lib/ui/RankBadge.svelte';
	import RatingDelta from '#lib/ui/RatingDelta.svelte';
	import RatingValue from '#lib/ui/RatingValue.svelte';
	import RelativeTime from '#lib/ui/RelativeTime.svelte';
	import Select from '#lib/ui/Select.svelte';
	import Skeleton from '#lib/ui/Skeleton.svelte';
	import Spinner from '#lib/ui/Spinner.svelte';
	import TextInput from '#lib/ui/TextInput.svelte';
	import Timer from '#lib/ui/Timer.svelte';

	const here = resolve('/dev/ui');

	/** Every semantic colour, as literal classes so Tailwind generates them. */
	const swatches = [
		['canvas', 'bg-canvas text-ink'],
		['surface', 'bg-surface text-ink'],
		['surface-2', 'bg-surface-2 text-ink'],
		['ink-muted', 'bg-surface text-ink-muted'],
		['line', 'bg-line text-ink'],
		['control', 'bg-control text-surface'],
		['accent', 'bg-accent text-on-accent'],
		['accent-soft', 'bg-accent-soft text-accent-soft-ink'],
		['success', 'bg-success text-on-success'],
		['success-soft', 'bg-success-soft text-success-soft-ink'],
		['danger', 'bg-danger text-on-danger'],
		['danger-soft', 'bg-danger-soft text-danger-soft-ink'],
		['warning', 'bg-surface text-warning'],
		['warning-soft', 'bg-warning-soft text-warning-soft-ink'],
		['focus', 'bg-focus text-surface'],
		['medal-gold', 'bg-medal-gold text-on-medal'],
		['medal-silver', 'bg-medal-silver text-on-medal'],
		['medal-bronze', 'bg-medal-bronze text-on-medal']
	] as const;

	const variants = ['primary', 'secondary', 'ghost', 'success', 'danger'] as const;
	const tones = ['neutral', 'accent', 'success', 'warning', 'danger'] as const;

	let loading = $state(false);
	let showErrors = $state(false);
	let username = $state('alice');
	let password = $state('');
	let score = $state('11');
	let game = $state('1');
	let rejectOpen = $state(false);
	let signOutOpen = $state(false);
	let accountTrigger = $state<HTMLElement | null>(null);

	const anHourAgo = new Date(Date.now() - 3_600_000).toISOString();

	function work() {
		loading = true;
		setTimeout(() => (loading = false), 2000);
	}
</script>

<svelte:head><title>UI kit · OpenLadder</title></svelte:head>

<main id="content" tabindex="-1" class="mx-auto w-full max-w-5xl space-y-10 px-4 py-8 md:px-6">
	<header class="space-y-1">
		<h1 tabindex="-1" class="text-2xl font-bold tracking-tight md:text-3xl">UI kit</h1>
		<p class="text-sm text-ink-muted">
			Development only. Components are in <code>#lib/ui</code>, tokens in
			<code>routes/layout.css</code>. Switch the system theme to see the dark one.
		</p>
	</header>

	<section class="space-y-3">
		<h2 class="text-lg font-semibold">Colours</h2>
		<ul class="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-6">
			{#each swatches as [name, classes] (name)}
				<li class={['rounded-lg border border-line p-3 text-sm font-semibold', classes]}>
					{name}
				</li>
			{/each}
		</ul>
	</section>

	<section class="space-y-3">
		<h2 class="text-lg font-semibold">Type</h2>
		<Card class="space-y-2">
			<p class="text-2xl font-bold tracking-tight md:text-3xl">Page title</p>
			<p class="text-lg font-semibold">Section title</p>
			<p class="text-base font-semibold">Card title</p>
			<p>Body text, 16 px, so inputs never zoom on iOS.</p>
			<p class="text-sm text-ink-muted">Secondary text</p>
			<p class="text-5xl font-extrabold tabular-nums">11 – 7</p>
			<p class="text-3xl font-bold tabular-nums md:text-4xl">1532</p>
			<p
				class="w-fit bg-linear-to-r from-wordmark-from to-wordmark-to bg-clip-text text-2xl font-bold tracking-tight text-transparent"
			>
				OpenLadder
			</p>
		</Card>
	</section>

	<section class="space-y-3">
		<h2 class="text-lg font-semibold">Buttons</h2>
		<div class="flex flex-wrap items-start gap-3">
			{#each variants as variant (variant)}
				<Button {variant}>{variant}</Button>
			{/each}
		</div>
		<div class="flex flex-wrap items-start gap-3">
			<Button variant="primary" size="lg" {loading} loadingLabel="Joining…" onclick={work}>
				Find match
			</Button>
			<Button variant="primary" {loading} onclick={work}>Report score</Button>
			<Button href={here}>A link</Button>
			<IconButton icon={Pencil} label="Rename your team" />
		</div>
		<div class="flex flex-wrap items-start gap-3">
			<Button variant="primary" unavailable="You're offline">Find match</Button>
		</div>
	</section>

	<section class="space-y-3">
		<h2 class="text-lg font-semibold">Badges and alerts</h2>
		<div class="flex flex-wrap gap-2">
			{#each tones as tone (tone)}
				<Badge {tone}>{tone}</Badge>
			{/each}
		</div>
		<div class="grid gap-3 md:grid-cols-2">
			<Alert tone="danger" title="Your session couldn't be verified">
				Reload the page and try again.
				{#snippet action()}<Button>Reload</Button>{/snippet}
			</Alert>
			<Alert tone="warning">Search paused. Resume to keep your place.</Alert>
			<Alert tone="success">Result confirmed.</Alert>
			<Alert tone="accent">Result rejected. Enter the correct score.</Alert>
		</div>
	</section>

	<section class="space-y-3">
		<h2 class="text-lg font-semibold">Forms</h2>
		<Card>
			<form novalidate class="grid gap-4 sm:grid-cols-2" onsubmit={(e) => e.preventDefault()}>
				<Field
					label="Username"
					hint="Case-sensitive."
					errors={showErrors ? ['A user with that username already exists.'] : []}
				>
					<TextInput
						bind:value={username}
						autocomplete="username"
						autocapitalize="none"
						autocorrect="off"
						spellcheck="false"
					/>
				</Field>
				<Field label="Password" errors={showErrors ? ['This password is too short.'] : []}>
					<PasswordInput bind:value={password} autocomplete="new-password" />
				</Field>
				<Field label="Score" errors={showErrors ? ['Enter a whole number.'] : []}>
					<NumberInput bind:value={score} scale="score" />
				</Field>
				<Field label="Game">
					<Select bind:value={game}>
						<option value="1">Ping pong</option>
						<option value="2">Chess</option>
					</Select>
				</Field>
				<div class="sm:col-span-2">
					<Button variant="secondary" onclick={() => (showErrors = !showErrors)}>
						{showErrors ? 'Hide errors' : 'Show errors'}
					</Button>
				</div>
			</form>
		</Card>
	</section>

	<section class="space-y-3">
		<h2 class="text-lg font-semibold">Display</h2>
		<div class="grid gap-3 sm:grid-cols-2">
			<LinkCard href={here}>
				<span class="flex items-center gap-3">
					<GameIcon icon="ping_pong" name="Ping pong" />
					<span class="min-w-0 flex-1">
						<span class="block font-semibold">Ping pong</span>
						<RatingValue value={1532} provisional={false} />
					</span>
				</span>
			</LinkCard>
			<LinkCard href={here}>
				<span class="flex items-center gap-3">
					<GameIcon icon={null} name="Chess" />
					<span class="min-w-0 flex-1">
						<span class="block font-semibold">Chess</span>
						<RatingValue value={1490} provisional />
					</span>
				</span>
			</LinkCard>
		</div>
		<Card class="space-y-3">
			<div class="flex flex-wrap items-center gap-3">
				<GameIcon icon="person" kind="queue" name="Singles" />
				<GameIcon icon="group" kind="queue" name="Doubles" />
				<GameIcon icon={null} kind="queue" name="Teams" />
				<GameIcon icon={null} name="tennis" />
			</div>
			<div class="flex flex-wrap items-center gap-4">
				<RatingValue value={1532} size="lg" />
				<RatingValue value={null} />
			</div>
			<div class="flex flex-wrap items-center gap-4">
				<RatingDelta value={12} />
				<RatingDelta value={-8} />
				<RatingDelta value={0} />
				<RatingDelta value={null} />
			</div>
			<div class="flex flex-wrap items-center gap-2">
				{#each [1, 2, 3, 7, null] as rank (rank)}<RankBadge {rank} />{/each}
			</div>
			<p class="flex flex-wrap gap-4 text-sm text-ink-muted">
				<span>Searching <Timer seconds={83} /></span>
				<span>Finished <RelativeTime iso={anHourAgo} /></span>
			</p>
		</Card>
	</section>

	<section class="space-y-3">
		<h2 class="text-lg font-semibold">Loading and empty</h2>
		<div class="grid gap-3 sm:grid-cols-2">
			<Card class="space-y-2">
				<Skeleton class="h-6 w-1/2" />
				<Skeleton class="h-24 w-full" />
				<Spinner label="Loading matches" />
			</Card>
			<Card>
				<EmptyState icon={History} title="No matches yet.">
					Your finished matches show up here.
					{#snippet action()}<Button variant="primary" href={here}>Find a match</Button
						>{/snippet}
				</EmptyState>
			</Card>
		</div>
		<Pagination page={2} numPages={5} href={(page) => `${here}?page=${page}`} />
	</section>

	<section class="space-y-3">
		<h2 class="text-lg font-semibold">Overlays</h2>
		<div class="flex flex-wrap items-center justify-between gap-3">
			<Button variant="danger" onclick={() => (rejectOpen = true)}>Reject</Button>
			<Dropdown label="alice, account menu" bind:triggerRef={accountTrigger}>
				{#snippet trigger()}alice{/snippet}
				{#snippet panel(close)}
					<p class="px-3 py-2 text-sm text-ink-muted">Signed in as alice</p>
					<Button variant="ghost" class="w-full" href={here}>Stats</Button>
					<Button
						variant="ghost"
						class="w-full"
						onclick={() => {
							close();
							signOutOpen = true;
						}}
					>
						Sign out
					</Button>
				{/snippet}
			</Dropdown>
		</div>
		<ConfirmDialog
			bind:open={rejectOpen}
			title="Reject 11 – 7?"
			confirmLabel="Reject"
			tone="danger"
			onconfirm={() => new Promise((done) => setTimeout(done, 1000))}
		>
			The score is cleared for everyone and someone reports it again.
		</ConfirmDialog>
		<ConfirmDialog
			bind:open={signOutOpen}
			title="Stop searching and sign out?"
			confirmLabel="Stop and sign out"
			onconfirm={() => {}}
			returnFocus={() => accountTrigger}
		>
			You're searching for Ping pong · Singles.
		</ConfirmDialog>
		<p class="text-sm text-ink-muted">
			Toasts and announcements need the Toaster and Announcer, which the root layout renders.
		</p>
	</section>
</main>
