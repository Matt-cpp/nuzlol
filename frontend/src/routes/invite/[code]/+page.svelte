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
			toasts.push(errorMessage(e), 'error');
		} finally {
			joining = false;
		}
	}
</script>

<section class="card box">
	{#if !session.me}
		<h1>Invitation</h1>
		<p class="muted">Connecte-toi pour rejoindre cette run, puis rouvre le lien.</p>
		<a class="btn primary" href="/">Se connecter</a>
	{:else if error}
		<h1>Invitation invalide</h1>
		<p class="muted">{error}</p>
		<a class="btn" href="/runs">Mes runs</a>
	{:else if preview}
		<h1>Rejoindre « {preview.run_name} »</h1>
		<p class="muted">
			Run {preview.kind === 'solo' ? 'solo' : "d'équipe"} · {preview.member_count} joueur{preview.member_count > 1 ? 's' : ''}
			· {preview.status === 'lobby' ? 'en préparation' : 'en cours'}
		</p>
		<p class="faint">Tu auras ton propre roster et tes propres starters ; tu verras ceux des autres en direct.</p>
		<button class="btn primary" onclick={join} disabled={joining}>Rejoindre la run</button>
	{:else}
		<p class="muted">Chargement…</p>
	{/if}
</section>

<style>
	.box {
		max-width: 520px;
		margin: 3rem auto;
		text-align: center;
	}
</style>
