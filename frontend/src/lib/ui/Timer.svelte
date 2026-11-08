<script lang="ts">
	import { formatDuration, formatDurationWords } from '#lib/format.ts';

	type Props = {
		seconds: number;
		/** What is being timed, for screen readers. */
		label?: string;
	};

	let { seconds, label = 'Waiting time' }: Props = $props();
</script>

<!-- role="timer" is implicitly aria-live="off": it is read on request, never every second -->
<span role="timer" aria-label="{label} {formatDurationWords(seconds)}" class="tabular-nums">
	{formatDuration(seconds)}
</span>
