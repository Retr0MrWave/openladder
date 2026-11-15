<script lang="ts">
	import ChartLine from '@lucide/svelte/icons/chart-line';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import type { RatingPointOut } from '#lib/api/client.ts';
	import { href } from '#lib/nav.ts';
	import Badge from '#lib/ui/Badge.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import RatingDelta from '#lib/ui/RatingDelta.svelte';
	import {
		areaPath,
		chartScales,
		chartSummary,
		linePath,
		MARGIN,
		MAX_DOTS,
		nearestIndex,
		needsYear,
		pointDate,
		pointLabel,
		shortDate,
		showsStart,
		START_RATING
	} from './chart';

	type Props = {
		/** My rating after each match, oldest first, as the API returns them. */
		points: RatingPointOut[];
		gameName: string;
	};

	let { points, gameName }: Props = $props();

	/** The gap between a point and the tooltip, in px. */
	const TOOLTIP_GAP = 12;

	let width = $state(0);
	let height = $state(0);
	let hoverArea = $state<HTMLDivElement>();
	let svg = $state<SVGSVGElement>();
	let tooltipWidth = $state(0);
	let tooltipHeight = $state(0);
	/** The match whose point the tooltip shows: by id, so it stays when new points still have it. */
	let activeId = $state<number | null>(null);

	const ratings = $derived(points.map((point) => point.rating));
	const scales = $derived(chartScales(ratings, width, height));
	const withYear = $derived(needsYear(points));
	const summary = $derived(chartSummary(points, gameName));
	const plotRight = $derived(width - MARGIN.right);
	const activeIndex = $derived(points.findIndex((point) => point.match_id === activeId));
	const active = $derived(activeIndex === -1 ? null : points[activeIndex]);

	const tooltip = $derived.by(() => {
		if (!active) return null;
		const px = scales.x(activeIndex);
		const py = scales.y(active.rating);
		// Centred on the point, without crossing the plot's edges
		const left = Math.max(0, Math.min(px - tooltipWidth / 2, width - tooltipWidth));
		// Under a point in the top half and over one in the bottom half, so it never hides it
		const top = py < height / 2 ? py + TOOLTIP_GAP : py - TOOLTIP_GAP - tooltipHeight;
		return { px, py, left, top: Math.max(0, Math.min(top, height - tooltipHeight)) };
	});

	function pick(event: PointerEvent) {
		if (!svg || points.length === 0) return;
		const px = event.clientX - svg.getBoundingClientRect().left;
		activeId = points[nearestIndex(scales.x, px, points.length)].match_id;
	}

	function leave(event: PointerEvent) {
		// A lifted finger leaves too: a touch closes it with the next tap elsewhere instead
		if (event.pointerType !== 'touch') activeId = null;
	}

	function tapOutside(event: PointerEvent) {
		if (active && !hoverArea?.contains(event.target as Node)) activeId = null;
	}

	function escape(event: KeyboardEvent) {
		if (active && event.key === 'Escape') activeId = null;
	}
</script>

<svelte:window onpointerdown={tapOutside} onkeydown={escape} />

{#snippet dateLabel(point: RatingPointOut, x: number, anchor: 'start' | 'middle' | 'end')}
	<text {x} y={height - 8} text-anchor={anchor} class="fill-ink-muted text-xs">
		{shortDate(pointDate(point), withYear)}
	</text>
{/snippet}

{#if points.length === 0}
	<EmptyState icon={ChartLine} title={summary} />
{:else}
	<figure class="space-y-3">
		<figcaption class="text-sm text-ink-muted">{summary}</figcaption>

		<!-- The plot and the tooltip are one hover area, so the pointer can move onto its link -->
		<div
			bind:this={hoverArea}
			bind:clientWidth={width}
			bind:clientHeight={height}
			class="relative h-50 md:h-65"
			role="presentation"
			onpointerleave={leave}
		>
			{#if width > 0 && height > 0}
				<!-- Hidden from screen readers and keyboards: the caption and the table say it all -->
				<svg bind:this={svg} aria-hidden="true" {width} {height} class="block">
					{#each scales.ticks as tick (tick)}
						<line
							x1={MARGIN.left}
							x2={plotRight}
							y1={scales.y(tick)}
							y2={scales.y(tick)}
							class="stroke-line"
						/>
						<text
							x={MARGIN.left - 8}
							y={scales.y(tick)}
							dy="0.32em"
							text-anchor="end"
							class="fill-ink-muted text-xs tabular-nums"
						>
							{tick}
						</text>
					{/each}

					{#if showsStart(scales.y.domain())}
						<g data-start>
							<line
								x1={MARGIN.left}
								x2={plotRight}
								y1={scales.y(START_RATING)}
								y2={scales.y(START_RATING)}
								stroke-dasharray="4 4"
								class="stroke-ink-muted"
							/>
							<text
								x={plotRight}
								y={scales.y(START_RATING) - 4}
								text-anchor="end"
								class="fill-ink-muted text-xs"
							>
								Start
							</text>
						</g>
					{/if}

					{#if points.length > 1}
						<path d={areaPath(ratings, scales)} class="fill-accent/10" />
						<path
							data-line
							d={linePath(ratings, scales)}
							fill="none"
							stroke-width="2.5"
							stroke-linejoin="round"
							stroke-linecap="round"
							class="stroke-accent"
						/>
					{/if}

					{#if points.length <= MAX_DOTS}
						{#each points as point, index (point.match_id)}
							<circle
								data-dot
								cx={scales.x(index)}
								cy={scales.y(point.rating)}
								r="3"
								class="fill-accent"
							/>
						{/each}
					{/if}

					{#if tooltip}
						<line
							x1={tooltip.px}
							x2={tooltip.px}
							y1={MARGIN.top}
							y2={height - MARGIN.bottom}
							stroke-dasharray="2 3"
							class="stroke-control"
						/>
						<circle
							data-active
							cx={tooltip.px}
							cy={tooltip.py}
							r="5"
							stroke-width="2.5"
							class="fill-surface stroke-accent"
						/>
					{/if}

					{#if points.length === 1}
						{@render dateLabel(points[0], scales.x(0), 'middle')}
					{:else}
						{@render dateLabel(points[0], MARGIN.left, 'start')}
						{@render dateLabel(points[points.length - 1], plotRight, 'end')}
					{/if}

					<!-- The whole plot is the target: a pointer or a tap picks the nearest match -->
					<rect
						data-target
						role="presentation"
						{width}
						{height}
						fill="transparent"
						onpointermove={pick}
						onpointerdown={pick}
					/>
				</svg>
			{/if}

			{#if active && tooltip}
				<div
					bind:offsetWidth={tooltipWidth}
					bind:offsetHeight={tooltipHeight}
					class="absolute z-10 max-w-full rounded-lg border border-line bg-surface px-3 py-1 text-sm shadow-sm"
					style:left="{tooltip.left}px"
					style:top="{tooltip.top}px"
				>
					<p class="pt-1 font-semibold tabular-nums">{pointLabel(active, withYear)}</p>
					<a
						href={href.match(active.match_id)}
						class="inline-flex min-h-11 items-center gap-1 font-semibold text-accent"
					>
						Open match<ChevronRight class="size-4" />
					</a>
				</div>
			{/if}
		</div>

		<!-- The keyboard and screen-reader way through the points, each linking to its match -->
		<details>
			<summary
				class="inline-flex min-h-11 cursor-pointer items-center font-semibold text-accent"
			>
				Show as table
			</summary>
			<!-- Positioned, so the sr-only texts inside scroll with it instead of widening the page -->
			<div class="relative overflow-x-auto">
				<table class="w-full text-sm">
					<caption class="sr-only">Your rating after each match in {gameName}</caption>
					<thead class="text-ink-muted">
						<tr class="border-b border-line">
							<th scope="col" class="py-2 pr-2 text-right font-medium sm:pr-3">
								<span aria-hidden="true">#</span><span class="sr-only"
									>Match number</span
								>
							</th>
							<th scope="col" class="py-2 pr-2 text-left font-medium sm:pr-3">Date</th
							>
							<th scope="col" class="py-2 pr-2 text-right font-medium sm:pr-3"
								>Rating</th
							>
							<th scope="col" class="py-2 pr-2 text-right font-medium sm:pr-3"
								>Change</th
							>
							<th scope="col" class="py-2 text-left font-medium">
								<span class="sr-only">Link</span>
							</th>
						</tr>
					</thead>
					<tbody>
						{#each points as point, index (point.match_id)}
							<tr class="border-b border-line last:border-0">
								<th
									scope="row"
									class="pr-2 text-right font-normal tabular-nums sm:pr-3"
								>
									{index + 1}
								</th>
								<td class="pr-2 whitespace-nowrap sm:pr-3"
									>{shortDate(pointDate(point), withYear)}</td
								>
								<td class="pr-2 text-right sm:pr-3">
									<span
										class="inline-flex flex-wrap items-center justify-end gap-x-2"
									>
										{#if point.provisional}<Badge tone="warning"
												>Provisional</Badge
											>{/if}
										<span class="font-semibold tabular-nums"
											>{point.rating}</span
										>
									</span>
								</td>
								<td class="pr-2 text-right sm:pr-3"
									><RatingDelta value={point.rating_delta} /></td
								>
								<td>
									<a
										href={href.match(point.match_id)}
										class="inline-flex min-h-11 items-center font-semibold text-accent"
									>
										Open<span class="sr-only">&nbsp;match {index + 1}</span>
									</a>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		</details>
	</figure>
{/if}
