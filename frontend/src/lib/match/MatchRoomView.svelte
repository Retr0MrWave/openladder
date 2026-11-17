<script lang="ts" module>
	import type { MatchOut } from '#lib/api/client.ts';

	export type PanelKind = 'report' | 'confirm' | 'waiting' | 'result';

	/** The action panel a match shows its viewer. */
	export function panelOf(match: MatchOut): PanelKind {
		if (match.status === 'awaiting_scores') return 'report';
		if (match.status === 'concluded') return 'result';
		return match.needs_my_confirmation ? 'confirm' : 'waiting';
	}

	/** What the match needs from the viewer, for the page title. */
	export function roomLabel(match: MatchOut): string {
		const labels: Record<PanelKind, string> = {
			report: 'Report score',
			confirm: 'Confirm result',
			waiting: 'Waiting for others',
			result: 'Finished'
		};
		return labels[panelOf(match)];
	}

	/** The old site's one-team-at-a-time scores, while the match awaits a full report. */
	const partialOf = (match: MatchOut) =>
		match.status === 'awaiting_scores' ? match.teams.map((team) => team.score).join() : '';
</script>

<script lang="ts">
	import { onMount, tick, untrack } from 'svelte';
	import { online } from 'svelte/reactivity/window';
	import type { ApiClient, TeamScoreIn, UserOut } from '#lib/api/client.ts';
	import { messages } from '#lib/api/messages.ts';
	import type { ApiResult } from '#lib/api/result.ts';
	import { formatScoreLine } from '#lib/format.ts';
	import type { LiveEnv } from '#lib/live/env.ts';
	import type { LiveSource } from '#lib/live/source.ts';
	import { errorCopy } from '#lib/shell/error-copy.ts';
	import ErrorView from '#lib/shell/ErrorView.svelte';
	import PageTitle from '#lib/shell/PageTitle.svelte';
	import { queue as appQueue, type QueueStore } from '#lib/stores/queue.svelte.ts';
	import Alert from '#lib/ui/Alert.svelte';
	import { announce } from '#lib/ui/announce.svelte.ts';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import { focusAfterSwap } from '#lib/ui/focus.ts';
	import MatchStatusBadge from '#lib/ui/MatchStatusBadge.svelte';
	import QueueLabel from '#lib/ui/QueueLabel.svelte';
	import RelativeTime from '#lib/ui/RelativeTime.svelte';
	import { describeChanges, type Draft } from './changes.ts';
	import ConfirmPanel from './ConfirmPanel.svelte';
	import ReportForm from './ReportForm.svelte';
	import ResultPanel from './ResultPanel.svelte';
	import { MatchRoom, type RoomCause } from './room.svelte.ts';
	import TeamCard from './TeamCard.svelte';
	import TeamNameEditor from './TeamNameEditor.svelte';
	import WaitingPanel from './WaitingPanel.svelte';

	type Props = {
		/** The match as the page loaded it; the room keeps it live from there. */
		initial: MatchOut;
		user: UserOut;
		api?: ApiClient;
		env?: LiveEnv;
		live?: LiveSource;
		queue?: QueueStore;
		/** Overrides the browser's own online state, for specs. */
		offline?: boolean;
	};

	let { initial, user, api, env, live, queue = appQueue, offline }: Props = $props();

	const uid = $props.id();
	const headingId = `${uid}-panel`;
	const notFound = errorCopy({ status: 404, routeId: '/(app)/matches/[match_id=id]' });

	// The page re-creates this view for each match id ({#key}), so keeping the first props is intended
	const me = untrack(() => user.id);
	const room = untrack(() => new MatchRoom({ initial, me, api, env, live, queue }));

	/** The report form's scores, by team index. Kept here, so they outlive the form. */
	let draft = $state<Draft>({});
	/** What the draft was prefilled with, to tell typing from the old site's partial scores. */
	let seeded: Draft = {};
	/** An action failed without changing anything. */
	let failure = $state<string | null>(null);
	let panel = $state<HTMLElement | null>(null);

	// Reject and withdraw ask first. The dialog lives here, so it outlives the panel it came from
	let asking = $state<{ withdraw: boolean; seen: TeamScoreIn[] } | null>(null);
	let dialogOpen = $state(false);
	let opener: HTMLElement | null = null;
	let afterReject: (() => HTMLElement | null | undefined) | null = null;

	const match = $derived(room.match);
	const kind = $derived(panelOf(match));
	const myTeam = $derived(match.teams.find((team) => team.index === match.my_team_index));
	const partial = $derived(
		match.status === 'awaiting_scores' && match.teams.some((team) => team.score !== null)
	);
	const notice = $derived(room.notice);
	const unavailable = $derived(
		(offline ?? online.current === false) ? "You're offline" : undefined
	);
	const asked = $derived(asking ? formatScoreLine(asking.seen.map(({ score }) => score)) : '');

	const heading = () => document.getElementById(headingId);

	/** The panel's height, and the viewport's above the fixed bars. */
	let panelHeight = $state(0);
	let screenHeight = $state(0);
	// Sticky only while it takes at most half the room, so the teams stay readable above it
	const sticky = $derived(panelHeight > 0 && panelHeight * 2 <= screenHeight);

	/** Whether the draft holds anything typed, beyond the old site's prefilled scores. */
	function typed(): boolean {
		return Object.entries(draft).some(
			([index, value]) => value.trim() !== (seeded[Number(index)] ?? '')
		);
	}

	/** The old site's partial scores prefill the form, unless something is typed already. */
	function seedPartial(source: MatchOut) {
		if (source.status !== 'awaiting_scores' || typed()) return;
		seeded = Object.fromEntries(
			source.teams.flatMap((team) =>
				team.score === null ? [] : [[team.index, `${team.score}`]]
			)
		);
		draft = { ...seeded };
	}

	seedPartial(untrack(() => initial));

	function changed(prev: MatchOut, next: MatchOut, cause: RoomCause) {
		const own = cause === 'poll' || cause === 'refetch' ? null : cause;
		// After a conflict, the store's notice tells the story
		if (cause !== 'refetch') {
			const typing = typed() ? draft : null;
			for (const change of describeChanges(prev, next, { me, draft: typing, own })) {
				if (change.kind === 'overtaken')
					room.say({ tone: 'warning', text: change.text, highlight: [] });
				else announce(change.text);
			}
		}

		if (next.status !== 'awaiting_scores') {
			// A report would now fail; the notice has quoted the draft if it mattered
			seeded = {};
			draft = {};
		} else if (own === 'reject') {
			// The rejected result, so fixing a typo is one edit
			seeded = {};
			draft = Object.fromEntries(
				prev.teams.map((team) => [team.index, `${team.score ?? ''}`])
			);
		} else if (prev.status !== 'awaiting_scores' || partialOf(prev) !== partialOf(next)) {
			seedPartial(next);
		}

		if (panelOf(prev) !== panelOf(next)) failure = null;
		if (cause === 'poll') keepFocus();
	}

	/**
	 * A poll may remove the control the viewer is on: the panel's buttons when it swaps, or the
	 * rename form when the match finishes. Focus then goes to the panel's heading, not <body>, or
	 * to the page's `h1` when the room itself has gone.
	 */
	function keepFocus() {
		const active = document.activeElement;
		if (!(active instanceof HTMLElement) || active === document.body) return;
		void tick().then(() => {
			if (!active.isConnected) void focusAfterSwap(heading);
		});
	}

	// A notice sits above the panel's heading, where focus lands after a conflict, so screen
	// readers would read past it: they hear each one once, like the room's other news
	$effect(() => {
		const text = notice?.text;
		if (text) untrack(() => announce(text));
	});

	// A poll that finds the match gone swaps the whole room for the not-found page. Before the
	// swap, so the focused control is still there: focus then goes to that page's heading
	$effect.pre(() => {
		if (room.gone) untrack(keepFocus);
	});

	onMount(() => {
		queue.acknowledge(room.match.id);
		const offChange = room.onChange(changed);
		const stop = room.start();
		return () => {
			stop();
			offChange();
		};
	});

	/**
	 * After an action: focus follows the new panel. A failure that changed nothing shows next to
	 * the panel, and the buttons work again.
	 */
	function settle(result: ApiResult<MatchOut>, error: string) {
		if (result.ok) {
			void focusAfterSwap(heading);
			return;
		}
		const { code, status } = result.problem;
		if (code === 'aborted' || status === 401) return;
		if (status === 404) void focusAfterSwap();
		else if (status === 409) void focusAfterSwap(heading);
		// A result that doesn't fit the teams: only a stale page sends one, and the room refetched
		else failure = code === 'validation_error' ? messages.bad_request : error;
	}

	async function report(scores: TeamScoreIn[]) {
		failure = null;
		settle(await room.report(scores), "Couldn't report the result. Try again.");
	}

	async function confirm() {
		failure = null;
		settle(await room.confirm(), "Couldn't confirm the result. Try again.");
	}

	function askReject(from: HTMLElement | null, withdraw = false) {
		const seen = room.result;
		if (!seen || room.busy || unavailable) return;
		opener = from;
		afterReject = null;
		asking = { withdraw, seen };
		dialogOpen = true;
	}

	/** Rejects the result the dialog quoted, so a change meanwhile isn't rejected unseen. */
	async function reject() {
		if (!asking) return;
		const { withdraw, seen } = asking;
		failure = null;
		const result = await room.reject(seen);
		if (result.ok) {
			const text = withdraw
				? 'Result withdrawn. Enter the correct score.'
				: 'Result rejected. Enter the correct score.';
			room.say({ tone: 'info', text, highlight: [] });
			afterReject = () => panel?.querySelector('input');
			return;
		}
		const { code, status } = result.problem;
		if (code === 'aborted' || status === 401) return;
		if (status === 409) afterReject = heading;
		else if (status === 404) afterReject = () => null;
		else {
			failure = withdraw
				? "Couldn't withdraw the result. Try again."
				: "Couldn't reject the result. Try again.";
		}
	}
</script>

{#snippet renameControl()}
	<TeamNameEditor
		name={myTeam?.name ?? ''}
		loading={room.busy === 'rename'}
		waiting={room.busy !== null && room.busy !== 'rename'}
		{unavailable}
		onsave={(name) => room.rename(name)}
		fallbackFocus={heading}
	/>
{/snippet}

{#if room.gone}
	<PageTitle text={notFound.title} />
	<div class="mx-auto max-w-3xl">
		<ErrorView copy={notFound} />
	</div>
{:else}
	<PageTitle text="{roomLabel(match)} · {match.queue.game.name}" />

	<div class="mx-auto max-w-3xl space-y-6">
		<!-- `peer`: while focus is up here, the action panel stops sticking, so it never hides the
			focused control -->
		<header class="peer space-y-2">
			<h1 tabindex="-1" class="text-2xl font-bold tracking-tight wrap-break-word md:text-3xl">
				<QueueLabel queue={match.queue} />
			</h1>
			<div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-muted">
				<MatchStatusBadge
					status={match.status}
					needsMyConfirmation={match.needs_my_confirmation}
				/>
				<span>Started <RelativeTime iso={match.created_at} /></span>
				{#if room.connection === 'retrying'}<span>Reconnecting…</span>{/if}
			</div>
		</header>

		<!-- In index order for everyone, so "Team 1 has 11" means the same on every phone -->
		<section aria-label="Teams" class="peer">
			<div
				class={match.teams.length === 2
					? 'grid grid-cols-1 gap-3 sm:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]'
					: 'grid grid-cols-1 gap-3 md:grid-cols-3'}
			>
				{#each match.teams as team, i (team.index)}
					{#if i === 1 && match.teams.length === 2}
						<p
							aria-hidden="true"
							class="self-center text-center font-semibold text-ink-muted"
						>
							vs
						</p>
					{/if}
					<TeamCard
						{team}
						status={match.status}
						mine={team.index === match.my_team_index}
						me={user.id}
						highlight={notice?.highlight.includes(team.index) ? notice.id : null}
						rename={team.index === match.my_team_index && match.status !== 'concluded'
							? renameControl
							: undefined}
					/>
				{/each}
			</div>
		</section>

		<!-- Sticky above the bottom bars on phones, but only when it fits, and not while focus is
			on the header or the teams (`peer`), which it would cover. Otherwise the page scrolls -->
		<section
			bind:this={panel}
			bind:offsetHeight={panelHeight}
			aria-labelledby={headingId}
			class={[
				'space-y-4 rounded-xl border border-line bg-surface p-4 md:p-5',
				sticky &&
					'peer-focus-within:static peer-focus-within:shadow-none max-md:tall:sticky max-md:tall:bottom-[var(--ol-fixed-bottom,0px)] max-md:tall:z-10 max-md:tall:shadow-sm'
			]}
		>
			{#if notice}
				{#key notice.id}
					<Alert tone={notice.tone === 'warning' ? 'warning' : 'accent'}
						>{notice.text}</Alert
					>
				{/key}
			{/if}

			{#if kind === 'report'}
				<ReportForm
					teams={match.teams}
					bind:draft
					{partial}
					loading={room.busy === 'report'}
					waiting={room.busy !== null && room.busy !== 'report'}
					{unavailable}
					{headingId}
					onreport={report}
				/>
			{:else if kind === 'confirm'}
				<ConfirmPanel
					{match}
					{headingId}
					busy={room.busy}
					{unavailable}
					highlight={notice && notice.highlight.length > 0 ? notice.id : null}
					onconfirm={confirm}
					onreject={(from) => askReject(from)}
				/>
			{:else if kind === 'waiting'}
				<WaitingPanel
					{match}
					{headingId}
					busy={room.busy}
					{unavailable}
					onreject={(from, withdraw) => askReject(from, withdraw)}
				/>
			{:else}
				<ResultPanel {match} me={user.id} {headingId} store={queue} {unavailable} />
			{/if}

			{#if failure}<Alert tone="danger">{failure}</Alert>{/if}
		</section>
	</div>

	<!-- Measures the viewport above the fixed bars, which the shell publishes as a CSS variable -->
	<div
		aria-hidden="true"
		bind:clientHeight={screenHeight}
		class="pointer-events-none invisible fixed inset-x-0 top-0 bottom-[var(--ol-fixed-bottom,0px)]"
	></div>

	<ConfirmDialog
		bind:open={dialogOpen}
		title="{asking?.withdraw ? 'Withdraw' : 'Reject'} {asked}?"
		confirmLabel={asking?.withdraw ? 'Withdraw result' : 'Reject result'}
		tone="danger"
		onconfirm={reject}
		returnFocus={() => (afterReject ? afterReject() : opener) ?? null}
	>
		The score is cleared for everyone and someone reports it again.
	</ConfirmDialog>
{/if}
