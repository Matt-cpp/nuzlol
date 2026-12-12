<script lang="ts">
	import { champions } from '#lib/state.svelte.ts';

	let {
		key,
		size = 44,
		dead = false,
		label = false
	}: { key: number; size?: number; dead?: boolean; label?: boolean } = $props();

	const name = $derived(champions.name(key));
	const src = $derived(champions.icon(key));
</script>

<figure class="champion" class:dead style="--size: {size}px" title={dead ? `${name} (mort)` : name}>
	{#if src}
		<img {src} alt={name} width={size} height={size} loading="lazy" />
	{:else}
		<span class="fallback" aria-label={name}>{name.slice(0, 2)}</span>
	{/if}
	{#if label}
		<figcaption>{name}</figcaption>
	{/if}
</figure>

<style>
	.champion {
		margin: 0;
		display: inline-flex;
		flex-direction: column;
		align-items: center;
		gap: 0.25rem;
		width: var(--size);
	}

	img,
	.fallback {
		width: var(--size);
		height: var(--size);
		border-radius: var(--radius-small);
		border: 1px solid var(--line-strong);
		object-fit: cover;
		background: var(--bg-sunken);
	}

	.fallback {
		display: grid;
		place-items: center;
		font-size: 0.75rem;
		color: var(--text-dim);
	}

	.dead img,
	.dead .fallback {
		filter: grayscale(1) brightness(0.55);
		border-color: rgb(226 93 93 / 0.4);
	}

	figcaption {
		font-size: 0.75rem;
		color: var(--text-dim);
		text-align: center;
		width: calc(var(--size) + 1.5rem);
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
</style>
