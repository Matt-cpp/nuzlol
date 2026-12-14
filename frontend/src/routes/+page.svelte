<script lang="ts">
	import { goto } from '$app/navigation';
	import { api } from '#lib/api.ts';
	import Icon from '#lib/components/Icon.svelte';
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
			toasts.error(error);
		}
	}

	const kindLabel = (run: RunSummary) => (run.kind === 'solo' ? 'Solo' : `Équipe · ${run.member_count} joueurs`);

	async function devLogin(event: SubmitEvent) {
		event.preventDefault();
		const form = event.currentTarget as HTMLFormElement;
		if (!form.checkValidity()) {
			form.classList.add('submitted');
			form.querySelector<HTMLElement>(':invalid')?.focus();
			return;
		}
		try {
			await api.post('/auth/dev-login', { display_name: devName });
			await session.refresh();
		} catch (error) {
			toasts.error(error);
		}
	}
</script>

{#if !session.me}
	<div class="home">
		<section class="hero">
			<p class="eyebrow">Nuzlocke pour League of Legends</p>
			<h1>Chaque défaite coûte un champion.</h1>
			<p class="lede">
				Un starter tiré au hasard, des parties de capture pour agrandir ton roster, et une mort
				définitive à chaque défaite. Seul ou entre amis, tout est suivi automatiquement grâce à
				l'API Riot.
			</p>
			<div class="auth">
				{#if config?.discord}
					<a class="btn primary large" href="/api/auth/discord/login">Se connecter avec Discord</a>
				{:else if config && !config.dev_login}
					<p class="callout warning">La connexion Discord n'est pas encore configurée sur ce serveur. Contacte l'administrateur pour l'activer.</p>
				{/if}
				{#if config?.dev_login}
					<form class="dev" onsubmit={devLogin} novalidate>
						<div class="field">
							<label for="dev-name">Pseudo <span class="optional">(connexion de développement)</span></label>
							<div class="row nowrap">
								<input id="dev-name" type="text" bind:value={devName} required maxlength="40" autocomplete="nickname" />
								<button class="btn" type="submit">Se connecter</button>
							</div>
							<p class="error">Indique un pseudo pour te connecter.</p>
						</div>
					</form>
				{/if}
			</div>
		</section>

		<section class="rules" aria-labelledby="rules-title">
			<h2 id="rules-title">Les règles</h2>
			<ol>
				<li><span class="step">1</span><div><h3>Starter</h3><p>Trois champions au hasard, tu en choisis un.</p></div></li>
				<li><span class="step">2</span><div><h3>Mort</h3><p>Perdre une partie tue le champion joué, pour de bon.</p></div></li>
				<li><span class="step">3</span><div><h3>Captures</h3><p>Chaque kill peut faire « drop » le champion tué, et une partie sur trois se termine par une roue de capture.</p></div></li>
				<li><span class="step">4</span><div><h3>Fin</h3><p>Plus aucun champion vivant : la run est terminée.</p></div></li>
			</ol>
		</section>
	</div>
{:else if choosing}
	<div class="page choose">
		<header class="titles">
			<h1>Sur quelle run joues-tu aujourd'hui ?</h1>
			<p class="lede">Tes prochaines parties compteront pour la run choisie. Tu pourras en changer à tout moment.</p>
		</header>
		<ul class="picker" aria-label="Runs en cours">
			{#each openRuns as run (run.id)}
				<li>
					<button class="pick" onclick={() => choose(run)}>
						<span class="pick-text">
							<span class="pick-name">{run.name}</span>
							<span class="meta-line">
								<span>{kindLabel(run)}</span>
								<span class="status" class:success={run.status === 'active'}>{run.status === 'lobby' ? 'En préparation' : 'En cours'}</span>
								{#if run.is_active}<span class="status accent">Run active</span>{/if}
							</span>
						</span>
						<Icon name="chevronRight" size={20} />
					</button>
				</li>
			{/each}
		</ul>
	</div>
{/if}

<style>
	.home {
		display: flex;
		flex-direction: column;
		gap: var(--space-16);
		padding-top: var(--space-8);
	}

	.hero {
		display: flex;
		flex-direction: column;
		gap: var(--space-4);
		max-width: 720px;
	}

	.eyebrow {
		color: var(--accent);
		font-size: var(--text-secondary);
		font-weight: var(--weight-medium);
	}

	.hero h1 {
		font-size: clamp(var(--text-h1), 5vw, 2.566rem);
		line-height: 1.1;
		letter-spacing: -0.02em;
	}

	.hero .lede {
		font-size: var(--text-h3);
	}

	.auth {
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		gap: var(--space-6);
		margin-top: var(--space-4);
	}

	.btn.large {
		min-height: 48px;
		padding: 0 var(--space-6);
		font-size: var(--text-body);
	}

	.dev {
		width: min(100%, 420px);
	}

	.nowrap {
		flex-wrap: nowrap;
	}

	.nowrap input {
		flex: 1;
	}

	.rules {
		display: flex;
		flex-direction: column;
		gap: var(--space-6);
	}

	.rules ol {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-wrap: wrap;
		border: 1px solid var(--border-1);
		border-radius: var(--radius);
		background: var(--surface-1);
		box-shadow: var(--edge);
		overflow: hidden;
	}

	.rules li {
		display: flex;
		gap: var(--space-3);
		flex: 1 1 220px;
		margin: -1px 0 0 -1px;
		padding: var(--space-6);
		border-top: 1px solid var(--border-1);
		border-left: 1px solid var(--border-1);
	}

	.rules h3 {
		font-size: var(--text-body);
		margin-bottom: var(--space-1);
	}

	.rules p {
		color: var(--fg-2);
		font-size: var(--text-secondary);
	}

	.step {
		display: grid;
		place-items: center;
		flex: none;
		width: 24px;
		height: 24px;
		border-radius: 50%;
		border: 1px solid var(--border-2);
		color: var(--fg-2);
		font-size: var(--text-meta);
		font-weight: var(--weight-semibold);
	}

	.choose {
		max-width: 640px;
		margin: 0 auto;
	}

	.picker {
		list-style: none;
		margin: 0;
		padding: 0;
		border: 1px solid var(--border-1);
		border-radius: var(--radius);
		background: var(--surface-1);
		box-shadow: var(--edge);
		overflow: hidden;
	}

	.picker li + li {
		border-top: 1px solid var(--border-1);
	}

	.pick {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-4);
		width: 100%;
		min-height: 72px;
		padding: var(--space-4) var(--space-6);
		border: 0;
		background: none;
		text-align: left;
		color: var(--fg-3);
		transition: background-color var(--motion-150) ease;
	}

	.pick:hover {
		background: var(--surface-2);
		color: var(--accent);
	}

	.pick-text {
		display: flex;
		flex-direction: column;
		gap: var(--space-1);
	}

	.pick-name {
		color: var(--fg);
		font-weight: var(--weight-medium);
	}

	@media (max-width: 767.98px) {
		.home {
			gap: var(--space-12);
			padding-top: 0;
		}
	}
</style>
