<script lang="ts">
	import { goto } from '$app/navigation';
	import { api, errorMessage } from '#lib/api.ts';
	import { session, toasts } from '#lib/state.svelte.ts';
	import type { RulesetRecord, RunKind, RunSummary } from '#lib/types.ts';

	let name = $state('');
	let kind = $state<RunKind>('solo');
	let creating = $state(false);
	let rulesetId = $state('');
	let rulesets = $state<RulesetRecord[]>([]);

	$effect(() => {
		if (session.loaded && !session.me) goto('/', { replaceState: true });
		else if (session.me) api.get<RulesetRecord[]>('/rulesets').then((r) => (rulesets = r));
	});

	const runs = $derived(session.me?.runs ?? []);
	const open = $derived(runs.filter((r) => r.status !== 'finished'));
	const finished = $derived(runs.filter((r) => r.status === 'finished'));

	async function create(event: SubmitEvent) {
		event.preventDefault();
		creating = true;
		try {
			const run = await api.post<RunSummary>('/runs', { name, kind, ruleset_id: rulesetId || null });
			await session.refresh();
			goto(`/runs/${run.id}`);
		} catch (error) {
			toasts.push(errorMessage(error), 'error');
		} finally {
			creating = false;
		}
	}

	async function activate(run: RunSummary) {
		try {
			await api.put('/me/active-run', { run_id: run.id });
			await session.refresh();
			toasts.push(`Tes parties comptent maintenant pour « ${run.name} »`, 'success');
		} catch (error) {
			toasts.push(errorMessage(error), 'error');
		}
	}

	async function remove(run: RunSummary) {
		const others = run.member_count > 1 ? ` Les ${run.member_count - 1} autres joueurs la perdront aussi.` : '';
		if (!confirm(`Supprimer définitivement « ${run.name} » et tout son historique ?${others}`)) return;
		try {
			await api.delete(`/runs/${run.id}`);
			await session.refresh();
			toasts.push(`« ${run.name} » a été supprimée`, 'success');
		} catch (error) {
			toasts.push(errorMessage(error), 'error');
		}
	}

	const statusLabel = { lobby: 'En préparation', active: 'En cours', finished: 'Terminée' };
</script>

<h1>Mes runs</h1>

{#if session.me && session.me.riot_accounts.length === 0}
	<p class="card warning">
		Aucun compte Riot lié : tes parties ne peuvent pas être suivies.
		<a href="/profile">Lier un compte</a>
	</p>
{/if}

<div class="layout">
	<section class="stack">
		<h2>En cours</h2>
		{#each open as run (run.id)}
			{@render runCard(run)}
		{:else}
			<p class="muted">Aucune run en cours. Crée-en une, ou rejoins celle d'un ami avec son lien d'invitation.</p>
		{/each}

		{#if finished.length}
			<h2>Terminées</h2>
			{#each finished as run (run.id)}
				{@render runCard(run)}
			{/each}
		{/if}
	</section>

	<form class="card create stack" onsubmit={create}>
		<h2>Nouvelle run</h2>
		<label>
			<span>Nom</span>
			<input type="text" bind:value={name} required maxlength="80" placeholder="Ma run Nuzlocke" />
		</label>
		<fieldset>
			<legend>Type</legend>
			<label class="row"><input type="radio" bind:group={kind} value="solo" /> Solo</label>
			<label class="row"><input type="radio" bind:group={kind} value="team" /> Équipe (chacun son roster, suivis ensemble)</label>
		</fieldset>
		<label>
			<span>Règles</span>
			<select bind:value={rulesetId}>
				<option value="">Nuzlocke classique (par défaut)</option>
				{#each rulesets as ruleset (ruleset.id)}
					<option value={ruleset.id}>{ruleset.name}</option>
				{/each}
			</select>
		</label>
		<p class="faint">Les règles sont figées à la création de la run. <a href="/rulesets">Gérer mes règles</a></p>
		<button class="btn primary" type="submit" disabled={creating}>Créer la run</button>
	</form>
</div>

{#snippet runCard(run: RunSummary)}
	<article class="card run row">
		<div class="info">
			<a href="/runs/{run.id}"><h3>{run.name}</h3></a>
			<p class="row">
				<span class="badge">{run.kind === 'solo' ? 'Solo' : `Équipe · ${run.member_count} joueurs`}</span>
				<span class="badge" class:loss={run.status === 'finished'}>{statusLabel[run.status]}</span>
				{#if run.role === 'owner'}<span class="badge gold">Owner</span>{/if}
				{#if run.is_active}<span class="badge capture">Run active</span>{/if}
			</p>
		</div>
		<div class="row actions">
			{#if run.status !== 'finished' && !run.is_active}
				<button class="btn small" onclick={() => activate(run)}>Jouer pour cette run</button>
			{/if}
			{#if run.role === 'owner'}
				<button class="btn small danger" onclick={() => remove(run)}>Supprimer</button>
			{/if}
		</div>
	</article>
{/snippet}

<style>
	.layout {
		display: grid;
		grid-template-columns: minmax(0, 1fr) 340px;
		gap: 1.5rem;
		align-items: start;
	}

	.run {
		justify-content: space-between;
	}

	.run h3 {
		margin: 0 0 0.3rem;
	}

	.run p {
		margin: 0;
	}

	.actions {
		justify-content: flex-end;
	}

	.create label {
		display: flex;
		flex-direction: column;
		gap: 0.3rem;
	}

	fieldset {
		border: 1px solid var(--line);
		border-radius: var(--radius-small);
		display: grid;
		gap: 0.4rem;
	}

	.warning {
		border-color: var(--warn);
		margin-bottom: 1.5rem;
	}

	@media (max-width: 860px) {
		.layout {
			grid-template-columns: 1fr;
		}

		.create {
			order: -1;
		}
	}
</style>
