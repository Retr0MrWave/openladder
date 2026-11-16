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
		chartLayout,
		chartScales,
		chartSummary,
		type LabelSizes,
		linePath,
		MAX_DOTS,
		nearestIndex,
		needsYear,
		pointDate,
		pointLabel,
		shortDate,
		showsStart,
		START_RATING
	} from './chart.ts';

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
	/** The axis labels' sizes, measured as they render, so the plot leaves them room. */
	let labels = $state<LabelSizes>({ tickWidth: 0, firstWidth: 0, lastWidth: 0, lineHeight: 0 });
	/** The match whose point the tooltip shows: by id, so it stays when new points still have it. */
	let activeId = $state<number | null>(null);

	const ratings = $derived(points.map((point) => point.rating));
	const layout = $derived(chartLayout(labels, width, points.length));
	const scales = $derived(chartScales(ratings, width, height, layout.margin));
	const withYear = $derived(needsYear(points));
	const firstDate = $derived(points.length > 0 ? shortDate(pointDate(points[0]), withYear) : '');
	const lastDate = $derived(
		points.length > 0 ? shortDate(pointDate(points.at(-1)!), withYear) : ''
	);
	const summary = $derived(chartSummary(points, gameName));
	const plotRight = $derived(width - layout.margin.right);
	const plotBottom = $derived(scales.y.range()[0]);
	const startY = $derived(scales.y(START_RATING));
	// "Start" sits over its line, or under it when the line is too near the top
	const startBelow = $derived(startY - layout.gap / 2 - labels.lineHeight < 0);
	const activeIndex = $derived(points.findIndex((point) => point.match_id === activeId));
	const active = $derived(activeIndex === -1 ? null : points[activeIndex]);

	/**
	 * The shift, as a CSS length, of a box placed at `at` px: `preferred` if it keeps the box between
	 * 0 and `size`, or else as far as it can go. A translate's % is the box's own size, so the browser
	 * works it out from the rendered box, which nothing has to measure first.
	 */
	function shift(at: number, size: number, preferred: string): string {
		return `max(${-at}px, min(${preferred}, calc(${size - at}px - 100%)))`;
	}

	const tooltip = $derived.by(() => {
		if (!active) return null;
		const px = scales.x(activeIndex);
		const py = scales.y(active.rating);
		// Under a point in the top half and over one in the bottom half, so it never hides it
		const below = py < height / 2;
		const top = below ? py + TOOLTIP_GAP : py - TOOLTIP_GAP;
		// Centred on the point, without crossing the plot's edges
		const translate = `${shift(px, width, '-50%')} ${shift(top, height, below ? '0px' : '-100%')}`;
		return { px, py, top, translate };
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

{#snippet dateLabel(text: string, x: number, row: number, anchor: 'start' | 'middle' | 'end')}
	<text
		{x}
		y={plotBottom + layout.gap + row * labels.lineHeight}
		dy="0.71em"
		text-anchor={anchor}
		class="fill-ink-muted text-xs"
	>
		{text}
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
			<!-- The axis labels as they render, measured for the margins: they grow with the text size -->
			<div aria-hidden="true" class="invisible absolute top-0 left-0 text-xs tabular-nums">
				<div bind:clientWidth={labels.tickWidth} class="w-max">
					{#each scales.ticks as tick (tick)}
						<div>{tick}</div>
					{/each}
				</div>
				<div
					bind:clientWidth={labels.firstWidth}
					bind:clientHeight={labels.lineHeight}
					class="w-max"
				>
					{firstDate}
				</div>
				<div bind:clientWidth={labels.lastWidth} class="w-max">{lastDate}</div>
			</div>

			{#if width > 0 && height > 0}
				<!-- Hidden from screen readers and keyboards: the caption and the table say it all -->
				<svg bind:this={svg} aria-hidden="true" {width} {height} class="block">
					{#each scales.ticks as tick (tick)}
						<line
							x1={layout.margin.left}
							x2={plotRight}
							y1={scales.y(tick)}
							y2={scales.y(tick)}
							class="stroke-line"
						/>
						<text
							x={layout.margin.left - layout.gap}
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
								x1={layout.margin.left}
								x2={plotRight}
								y1={startY}
								y2={startY}
								stroke-dasharray="4 4"
								class="stroke-ink-muted"
							/>
							<text
								x={plotRight}
								y={startBelow ? startY + layout.gap / 2 : startY - layout.gap / 2}
								dy={startBelow ? '0.71em' : undefined}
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
							y1={layout.margin.top}
							y2={plotBottom}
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
						{@render dateLabel(firstDate, scales.x(0), 0, 'middle')}
					{:else}
						{@render dateLabel(firstDate, layout.margin.left, 0, 'start')}
						{@render dateLabel(lastDate, plotRight, layout.dateRows - 1, 'end')}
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
				<!-- As wide as its text, so where it sits can't squeeze it: only the plot's width can -->
				<div
					class="absolute z-10 w-max max-w-full rounded-lg border border-line bg-surface px-3 py-1 text-sm shadow-sm"
					style:left="{tooltip.px}px"
					style:top="{tooltip.top}px"
					style:translate={tooltip.translate}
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
