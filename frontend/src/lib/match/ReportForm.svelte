<script lang="ts" module>
	import { MAX_SCORE } from './ScoreInput.svelte';

	export type ScoreCheck = { ok: true; value: number } | { ok: false; error: string };

	/** A score as the API takes it: a whole number from 0 up. */
	export function checkScore(text: string): ScoreCheck {
		const trimmed = text.trim();
		if (trimmed === '') return { ok: false, error: 'Enter a score.' };
		if (!/^\d+$/.test(trimmed)) return { ok: false, error: 'Enter a whole number, 0 or more.' };
		const value = Number(trimmed);
		if (value > MAX_SCORE) return { ok: false, error: `Enter a number up to ${MAX_SCORE}.` };
		return { ok: true, value };
	}
</script>

<script lang="ts">
	import type { TeamOut, TeamScoreIn } from '#lib/api/client.ts';
	import { formatScoreLine } from '#lib/format.ts';
	import Button from '#lib/ui/Button.svelte';
	import type { Draft } from './changes.ts';
	import ScoreInput from './ScoreInput.svelte';

	type Props = {
		teams: TeamOut[];
		/** The scores as typed, by team index. The room owns it, so it outlives this form. */
		draft: Draft;
		/** Some scores came from the old site's one-team-at-a-time report. */
		partial?: boolean;
		/** The report is being sent. */
		loading?: boolean;
		/** Another action is running. */
		waiting?: boolean;
		unavailable?: string;
		/** The id of the form's heading, which the room focuses after a swap. */
		headingId: string;
		onreport: (scores: TeamScoreIn[]) => void;
	};

	let {
		teams,
		draft = $bindable(),
		partial = false,
		loading = false,
		waiting = false,
		unavailable,
		headingId,
		onreport
	}: Props = $props();

	const uid = $props.id();

	let errors = $state<Record<number, string[]>>({});
	let inputs = $state<(HTMLInputElement | null)[]>([]);

	const checks = $derived(teams.map((team) => checkScore(draft[team.index] ?? '')));
	const label = $derived.by(() => {
		if (teams.length !== 2) return 'Report result';
		const scores = checks.flatMap((check) => (check.ok ? [check.value] : []));
		return scores.length === 2 ? `Report ${formatScoreLine(scores)}` : 'Report result';
	});

	function submit(event: SubmitEvent) {
		event.preventDefault();
		if (loading || waiting || unavailable) return;

		const found: Record<number, string[]> = {};
		const scores: TeamScoreIn[] = [];
		teams.forEach((team, i) => {
			const check = checks[i];
			if (check.ok) scores.push({ team_index: team.index, score: check.value });
			else found[team.index] = [check.error];
		});
		errors = found;

		const first = teams.findIndex((team) => found[team.index]);
		if (first !== -1) inputs[first]?.focus();
		else onreport(scores);
	}
</script>

<!-- novalidate: the scores are checked here, so the browser's own bubbles never pre-empt it -->
<form novalidate aria-labelledby={headingId} class="space-y-4" onsubmit={submit}>
	<h2 id={headingId} tabindex="-1" class="text-lg font-semibold">Report the result</h2>
	{#if partial}
		<p class="text-sm text-ink-muted">Partly reported from the old site. Check both scores.</p>
	{/if}
	<div class={['grid gap-4', teams.length > 1 && 'sm:grid-cols-2']}>
		{#each teams as team, i (team.index)}
			<ScoreInput
				label="{team.name} score"
				bind:value={() => draft[team.index] ?? '', (value) => (draft[team.index] = value)}
				bind:ref={() => inputs[i] ?? null, (element) => (inputs[i] = element)}
				errors={errors[team.index]}
				last={i === teams.length - 1}
				onnext={() => inputs[i + 1]?.focus()}
			/>
		{/each}
	</div>
	<div>
		<Button
			type="submit"
			variant="primary"
			size="lg"
			{loading}
			loadingLabel="Reporting…"
			aria-disabled={waiting}
			aria-describedby="{uid}-hint"
			{unavailable}
		>
			{label}
		</Button>
		<p id="{uid}-hint" class="mt-1 text-sm text-ink-muted">
			Everyone else in the match will be asked to confirm.
		</p>
	</div>
</form>
