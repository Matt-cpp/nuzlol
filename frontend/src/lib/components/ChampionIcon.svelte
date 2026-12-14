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
		border: 1px solid var(--border-2);
		object-fit: cover;
		background: var(--surface-sunken);
	}

	.fallback {
		display: grid;
		place-items: center;
		font-size: var(--text-meta);
		color: var(--fg-2);
	}

	.dead img,
	.dead .fallback {
		filter: grayscale(1) brightness(0.55);
		border-color: color-mix(in srgb, var(--danger) 40%, transparent);
	}

	figcaption {
		font-size: var(--text-meta);
		line-height: var(--leading-meta);
		color: var(--fg-2);
		text-align: center;
		width: calc(var(--size) + 1.5rem);
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
</style>
