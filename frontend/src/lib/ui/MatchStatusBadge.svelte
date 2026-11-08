<script lang="ts">
	import type { MatchStatus } from '#lib/api/client.ts';
	import Badge, { type Tone } from './Badge.svelte';

	type Props = {
		status: MatchStatus;
		/** `null` when the source doesn't say whose turn it is. */
		needsMyConfirmation?: boolean | null;
	};

	let { status, needsMyConfirmation = null }: Props = $props();

	/** What the player should do, or what the match is waiting for. */
	const label = $derived.by((): { text: string; tone: Tone } => {
		if (status === 'awaiting_scores') return { text: 'Report score', tone: 'accent' };
		if (status === 'concluded') return { text: 'Finished', tone: 'neutral' };
		if (needsMyConfirmation) return { text: 'Confirm result', tone: 'accent' };
		if (needsMyConfirmation === false) return { text: 'Waiting for others', tone: 'neutral' };
		return { text: 'Awaiting confirmation', tone: 'neutral' };
	});
</script>

<Badge tone={label.tone}>{label.text}</Badge>
