<script lang="ts">
	import '../app.css';
	import { page } from '$app/state';
	import { api } from '#lib/api.ts';
	import { champions, session, toasts } from '#lib/state.svelte.ts';

	let { children } = $props();

	$effect(() => {
		session.refresh().catch(() => toasts.push('Serveur injoignable', 'error'));
		champions.load().catch(() => {});
	});

	async function logout() {
		await api.post('/auth/logout');
		await session.refresh();
		location.href = '/';
	}

	const activeRun = $derived(session.me?.runs.find((r) => r.is_active));
</script>

<header class="topbar">
	<a class="brand" href="/" aria-label="Accueil">
		<img src="/favicon.svg" alt="" width="28" height="28" />
		<span>Nuzlocke <strong>LoL</strong></span>
	</a>
	{#if session.me}
		<nav aria-label="Navigation principale">
			{#if activeRun}
				<a href="/runs/{activeRun.id}" class:current={page.url.pathname === `/runs/${activeRun.id}`}>
					Run active
				</a>
			{/if}
			<a href="/runs" class:current={page.url.pathname === '/runs'}>Mes runs</a>
			<a href="/rulesets" class:current={page.url.pathname.startsWith('/rulesets')}>Règles</a>
			<a href="/profile" class:current={page.url.pathname === '/profile'}>Profil</a>
		</nav>
		<div class="user">
			{#if session.me.user.avatar_url}
				<img src={session.me.user.avatar_url} alt="" width="28" height="28" />
			{/if}
			<span class="name">{session.me.user.display_name}</span>
			<button class="btn ghost small" onclick={logout}>Déconnexion</button>
		</div>
	{/if}
</header>

<main>
	{#if session.loaded}
		{@render children()}
	{:else}
		<p class="muted loading">Chargement…</p>
	{/if}
</main>

<div class="toasts" aria-live="polite">
	{#each toasts.items as toast (toast.id)}
		<button class="toast {toast.kind}" onclick={() => toasts.dismiss(toast.id)}>{toast.text}</button>
	{/each}
</div>

<style>
	.topbar {
		display: flex;
		align-items: center;
		gap: 1.5rem;
		padding: 0.75rem clamp(1rem, 4vw, 2.5rem);
		border-bottom: 1px solid var(--line);
		background: rgb(11 15 23 / 0.85);
		backdrop-filter: blur(8px);
		position: sticky;
		top: 0;
		z-index: 10;
		flex-wrap: wrap;
	}

	.brand {
		display: flex;
		align-items: center;
		gap: 0.55rem;
		color: var(--text);
		font-family: var(--font-title);
		font-size: 1.1rem;
		text-decoration: none;
	}

	.brand strong {
		color: var(--gold-strong);
	}

	nav {
		display: flex;
		gap: 1.1rem;
		flex: 1;
	}

	nav a {
		color: var(--text-dim);
		font-weight: 600;
		padding: 0.2rem 0;
		border-bottom: 2px solid transparent;
	}

	nav a:hover,
	nav a.current {
		color: var(--text);
		text-decoration: none;
		border-bottom-color: var(--gold);
	}

	.user {
		display: flex;
		align-items: center;
		gap: 0.6rem;
	}

	.user img {
		border-radius: 50%;
	}

	main {
		max-width: 1200px;
		margin: 0 auto;
		padding: clamp(1rem, 3vw, 2rem) clamp(1rem, 4vw, 2.5rem) 4rem;
	}

	.loading {
		text-align: center;
		padding: 4rem 0;
	}

	.toasts {
		position: fixed;
		bottom: 1rem;
		right: 1rem;
		display: flex;
		flex-direction: column;
		gap: 0.5rem;
		z-index: 50;
		max-width: min(420px, calc(100vw - 2rem));
	}

	.toast {
		text-align: left;
		padding: 0.75rem 1rem;
		border-radius: var(--radius-small);
		border: 1px solid var(--line-strong);
		background: var(--bg-raised);
		box-shadow: var(--shadow);
	}

	.toast.error {
		border-color: var(--loss);
	}

	.toast.success {
		border-color: var(--win);
	}

	@media (max-width: 640px) {
		.user .name {
			display: none;
		}

		nav {
			order: 3;
			flex-basis: 100%;
		}
	}
</style>
