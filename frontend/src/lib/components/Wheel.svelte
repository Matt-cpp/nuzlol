<script lang="ts">
	import Dialog from '#lib/components/Dialog.svelte';
	import { champions } from '#lib/state.svelte.ts';
	import type { WheelSpin } from '#lib/types.ts';
	import { finalRotation, labelPosition, sectorPath, segments, stableOffset } from '#lib/wheel.ts';

	let {
		spin,
		playerName,
		onclose
	}: { spin: WheelSpin; playerName: string; onclose: () => void } = $props();

	const SIZE = 320;
	const R = 150;
	const C = SIZE / 2;
	// Animation de jeu (pas de l'interface) : seule exception documentée aux durées 100–300 ms.
	// Avec « réduire les animations », la roue s'arrête directement sur le résultat.
	const REDUCED = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
	const DURATION = REDUCED ? 0 : 5200;
	const COLORS = ['#1d3b5a', '#3a2a55', '#1f4a43', '#4d3417', '#2a3f1e', '#4a1f2e', '#203a4f', '#463f1a'];

	const segs = $derived(segments(spin.candidates, spin.weights));
	const target = $derived(finalRotation(segs, spin.result, 6, stableOffset(spin.match_id)));
	const total = $derived(spin.weights.reduce((a, b) => a + b, 0));

	let rotation = $state(0);
	let done = $state(false);

	$effect(() => {
		// Laisse le navigateur peindre la roue à 0° avant de lancer la rotation.
		const frame = requestAnimationFrame(() => {
			rotation = target;
		});
		const timer = setTimeout(() => (done = true), DURATION ? DURATION + 150 : 0);
		return () => {
			cancelAnimationFrame(frame);
			clearTimeout(timer);
		};
	});

</script>

<Dialog
	open
	title="Roue de capture : {playerName}"
	description="Tirage décidé et enregistré par le serveur, vérifiable en fin de run."
	closeOnBackdrop={done}
	{onclose}
>
	{#snippet children()}

		<div class="wheel-wrap" style="--size: {SIZE}px">
			<div class="pointer" aria-hidden="true"></div>
			<svg
				viewBox="0 0 {SIZE} {SIZE}"
				width={SIZE}
				height={SIZE}
				style="transform: rotate({rotation}deg); transition-duration: {DURATION}ms"
				aria-hidden="true"
			>
				<defs>
					{#each segs as seg (seg.key)}
						<clipPath id="clip-{seg.key}">
							<circle cx={labelPosition(C, C, R, seg)[0]} cy={labelPosition(C, C, R, seg)[1]} r="17" />
						</clipPath>
					{/each}
				</defs>
				<circle cx={C} cy={C} r={R + 6} fill="#0b0f17" stroke="#d6a84a" stroke-width="3" />
				{#each segs as seg, i (seg.key)}
					{@const [lx, ly] = labelPosition(C, C, R, seg)}
					<path d={sectorPath(C, C, R, seg.start, seg.end)} fill={COLORS[i % COLORS.length]} stroke="#0b0f17" stroke-width="2" />
					{#if champions.icon(seg.key)}
						<image
							href={champions.icon(seg.key)}
							x={lx - 17}
							y={ly - 17}
							width="34"
							height="34"
							clip-path="url(#clip-{seg.key})"
							transform="rotate({(seg.start + seg.end) / 2} {lx} {ly})"
						/>
					{/if}
				{/each}
				<circle cx={C} cy={C} r="22" fill="#121927" stroke="#d6a84a" stroke-width="3" />
			</svg>
		</div>

		<ul class="odds">
			{#each segs as seg (seg.key)}
				<li class:winner={done && seg.key === spin.result}>
					<span>{champions.name(seg.key)}</span>
					<span class="odd">{Math.round((seg.weight / total) * 100)} %</span>
				</li>
			{/each}
		</ul>

		<p class="result" aria-live="polite">
			{#if done}
				<strong>{champions.name(spin.result)}</strong> rejoint le roster de {playerName} !
			{:else}
				La roue tourne…
			{/if}
		</p>
	{/snippet}
	{#snippet footer()}
		<button class="btn primary" onclick={onclose}>{done ? 'Fermer' : 'Passer l’animation'}</button>
	{/snippet}
</Dialog>

<style>
	.wheel-wrap {
		position: relative;
		width: var(--size);
		max-width: 100%;
		margin: 0 auto;
		aspect-ratio: 1;
	}

	svg {
		width: 100%;
		height: auto;
		transition-property: transform;
		transition-timing-function: cubic-bezier(0.12, 0.6, 0.12, 1);
	}

	.pointer {
		position: absolute;
		top: -6px;
		left: 50%;
		transform: translateX(-50%);
		width: 0;
		height: 0;
		border-left: 12px solid transparent;
		border-right: 12px solid transparent;
		border-top: 24px solid var(--accent);
		z-index: 1;
	}

	.odds {
		list-style: none;
		padding: 0;
		margin: var(--space-4) 0 0;
		border: 1px solid var(--border-1);
		border-radius: var(--radius-small);
		font-size: var(--text-secondary);
	}

	.odds li {
		display: flex;
		justify-content: space-between;
		padding: var(--space-2) var(--space-3);
	}

	.odds li + li {
		border-top: 1px solid var(--border-1);
	}

	.odd {
		color: var(--fg-3);
		font-variant-numeric: tabular-nums;
	}

	.odds li.winner {
		background: color-mix(in srgb, var(--capture) 12%, transparent);
		color: var(--capture);
		font-weight: var(--weight-semibold);
	}

	.result {
		margin-top: var(--space-4);
		min-height: 1.6em;
		text-align: center;
	}

	.result strong {
		color: var(--capture);
	}
</style>
