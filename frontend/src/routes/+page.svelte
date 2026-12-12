<script lang="ts">
	import { goto } from '$app/navigation';
	import { api, errorMessage } from '#lib/api.ts';
	import { session, toasts } from '#lib/state.svelte.ts';
	import type { AuthConfig, RunSummary } from '#lib/types.ts';

	let config = $state<AuthConfig | null>(null);
	let devName = $state('');
	let choosing = $state(false);
	let routed = false; // décision prise une seule fois par arrivée sur la page

	const openRuns = $derived((session.me?.runs ?? []).filter((r) => r.status !== 'finished'));

	$effect(() => {
		if (!session.me) {
			api.get<AuthConfig>('/auth/config').then((c) => (config = c));
			return;
		}
		if (routed) return;
		routed = true;
		// En arrivant : une seule run en cours → on y va directement (et elle devient active).
		if (openRuns.length === 0) goto('/runs', { replaceState: true });
		else if (openRuns.length === 1) choose(openRuns[0]!);
		else choosing = true;
	});

	async function choose(run: RunSummary) {
		try {
			if (!run.is_active) await api.put('/me/active-run', { run_id: run.id });
			await session.refresh();
			goto(`/runs/${run.id}`, { replaceState: true });
		} catch (error) {
			toasts.push(errorMessage(error), 'error');
		}
	}

	async function devLogin(event: SubmitEvent) {
		event.preventDefault();
		try {
			await api.post('/auth/dev-login', { display_name: devName });
			await session.refresh();
		} catch (error) {
			toasts.push(errorMessage(error), 'error');
		}
	}
</script>

{#if !session.me}
	<section class="hero">
		<h1>Le Nuzlocke, version League of Legends</h1>
		<p class="muted">
			Un starter tiré au hasard. Une défaite et ton champion meurt pour de bon. Des parties de
			capture pour agrandir ton roster. Seul ou entre amis, tout est suivi automatiquement
			grâce à l'API Riot.
		</p>
		<div class="actions">
			{#if config?.discord}
				<a class="btn primary" href="/api/auth/discord/login">Se connecter avec Discord</a>
			{:else if config && !config.dev_login}
				<p class="faint">La connexion Discord n'est pas encore configurée sur ce serveur.</p>
			{/if}
			{#if config?.dev_login}
				<form class="row" onsubmit={devLogin}>
					<label class="sr-only" for="dev-name">Pseudo</label>
					<input id="dev-name" type="text" placeholder="Pseudo (connexion de dev)" bind:value={devName} required maxlength="40" />
					<button class="btn" type="submit">Connexion de dev</button>
				</form>
			{/if}
		</div>
		<ol class="rules">
			<li><strong>Starter</strong> : trois champions au hasard, tu en choisis un.</li>
			<li><strong>Mort</strong> : perdre une partie tue le champion joué.</li>
			<li><strong>Captures</strong> : chaque kill peut faire « drop » le champion tué, et une partie sur trois est une partie de capture avec une roue en fin de partie.</li>
			<li><strong>Fin</strong> : plus aucun champion vivant, la run est terminée.</li>
		</ol>
	</section>
{:else if choosing}
	<section class="choose">
		<h1>Sur quelle run joues-tu aujourd'hui ?</h1>
		<p class="muted">Tes prochaines parties seront comptées pour la run choisie. Tu pourras en changer à tout moment.</p>
		<div class="grid">
			{#each openRuns as run (run.id)}
				<button class="card pick" class:active={run.is_active} onclick={() => choose(run)}>
					<h2>{run.name}</h2>
					<p class="row">
						<span class="badge">{run.kind === 'solo' ? 'Solo' : `Équipe · ${run.member_count}`}</span>
						<span class="badge">{run.status === 'lobby' ? 'En préparation' : 'En cours'}</span>
						{#if run.is_active}<span class="badge gold">Active</span>{/if}
					</p>
				</button>
			{/each}
		</div>
	</section>
{/if}

<style>
	.hero {
		max-width: 720px;
		margin: 3rem auto;
		text-align: center;
	}

	.hero h1 {
		font-size: clamp(1.8rem, 5vw, 2.8rem);
	}

	.actions {
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 1rem;
		margin: 2rem 0;
	}

	.rules {
		text-align: left;
		margin: 2rem auto 0;
		max-width: 560px;
		color: var(--text-dim);
		display: grid;
		gap: 0.4rem;
	}

	.choose {
		max-width: 900px;
		margin: 2rem auto;
	}

	.grid {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
		gap: 1rem;
		margin-top: 1.5rem;
	}

	.pick {
		text-align: left;
		color: inherit;
	}

	.pick:hover,
	.pick.active {
		border-color: var(--gold);
	}
</style>
