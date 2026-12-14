<!-- Pattern 3 — Formulaire (carte centrée) : rejoindre une run par invitation. -->
<script lang="ts">
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { api, errorMessage } from '#lib/api.ts';
	import { session, toasts } from '#lib/state.svelte.ts';
	import type { InvitePreview, RunSummary } from '#lib/types.ts';

	const code = $derived(page.params.code ?? '');
	let preview = $state<InvitePreview | null>(null);
	let error = $state<string | null>(null);
	let joining = $state(false);

	$effect(() => {
		if (!session.me || !code) return;
		api
			.get<InvitePreview>(`/invites/${encodeURIComponent(code)}`)
			.then((p) => (preview = p))
			.catch((e) => (error = errorMessage(e)));
	});

	async function join() {
		joining = true;
		try {
			const run = await api.post<RunSummary>(`/invites/${encodeURIComponent(code)}/join`);
			await session.refresh();
			toasts.push(`Bienvenue dans « ${run.name} » !`, 'success');
			goto(`/runs/${run.id}`);
		} catch (e) {
			toasts.error(e);
		} finally {
			joining = false;
		}
	}
</script>

<div class="wrap">
	<section class="panel box" aria-busy={!session.me || error || preview ? undefined : 'true'}>
		{#if !session.me}
			<h1>Rejoindre une run</h1>
			<p class="muted">Connecte-toi pour rejoindre cette run, puis rouvre ce lien d'invitation.</p>
			<a class="btn primary" href="/" data-sveltekit-reload>Se connecter</a>
		{:else if error}
			<h1>Invitation inutilisable</h1>
			<p class="muted">{error} Demande un nouveau lien à l'owner de la run.</p>
			<a class="btn" href="/runs">Voir mes runs</a>
		{:else if preview}
			<p class="eyebrow">Invitation</p>
			<h1>Rejoindre « {preview.run_name} »</h1>
			<div class="meta-line">
				<span>Run {preview.kind === 'solo' ? 'solo' : "d'équipe"}</span>
				<span>{preview.member_count} joueur{preview.member_count > 1 ? 's' : ''}</span>
				<span class="status" class:success={preview.status === 'active'} class:hollow={preview.status === 'lobby'}>
					{preview.status === 'lobby' ? 'En préparation' : 'En cours'}
				</span>
			</div>
			<p class="muted">Tu auras ton propre roster et tes propres starters ; tu verras ceux des autres en direct.</p>
			<button class="btn primary" onclick={join} disabled={joining} aria-busy={joining}>Rejoindre la run</button>
		{:else}
			<div class="skeleton" style="height: 24px; width: 60%"></div>
			<div class="skeleton" style="height: 64px"></div>
		{/if}
	</section>
</div>

<style>
	.wrap {
		display: grid;
		place-items: center;
		padding-top: var(--space-12);
	}

	.box {
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		gap: var(--space-4);
		width: min(100%, 480px);
	}

	.eyebrow {
		color: var(--accent);
		font-size: var(--text-secondary);
		font-weight: var(--weight-medium);
		margin-bottom: calc(-1 * var(--space-2));
	}

	.box .btn {
		margin-top: var(--space-2);
	}

	@media (max-width: 767.98px) {
		.wrap {
			padding-top: 0;
		}
	}
</style>
