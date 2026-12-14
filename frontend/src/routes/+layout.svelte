<script lang="ts">
	import '../app.css';
	import { page } from '$app/state';
	import { afterNavigate } from '$app/navigation';
	import { api } from '#lib/api.ts';
	import Dialog from '#lib/components/Dialog.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import { champions, confirmation, session, toasts } from '#lib/state.svelte.ts';

	let { children } = $props();
	let menuOpen = $state(false);

	$effect(() => {
		session.refresh().catch((error) => toasts.error(error));
		champions.load().catch(() => {});
	});

	afterNavigate(() => (menuOpen = false));

	async function logout() {
		await api.post('/auth/logout');
		await session.refresh();
		location.href = '/';
	}

	const activeRun = $derived(session.me?.runs.find((r) => r.is_active));
	const path = $derived(page.url.pathname);
	const links = $derived([
		...(activeRun ? [{ href: `/runs/${activeRun.id}`, label: 'Run active', current: path.startsWith(`/runs/${activeRun.id}`) }] : []),
		{ href: '/runs', label: 'Mes runs', current: path === '/runs' || (path.startsWith('/runs/') && !path.startsWith(`/runs/${activeRun?.id}`)) },
		{ href: '/rulesets', label: 'Règles', current: path.startsWith('/rulesets') },
		{ href: '/profile', label: 'Profil', current: path === '/profile' }
	]);

	function onkeydown(event: KeyboardEvent) {
		if (event.key === 'Escape' && menuOpen) menuOpen = false;
	}

	async function copyDetails(details: string) {
		await navigator.clipboard.writeText(details);
		toasts.push('Détails copiés', 'success');
	}
</script>

<svelte:window {onkeydown} />

<header class="topbar">
	<div class="bar">
		<a class="brand" href="/app" aria-label="Nuzlocke LoL, ma run">
			<svg class="mark" viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><circle cx="6.5" cy="6.5" r="4.5" /><circle cx="17.5" cy="6.5" r="4.5" /><circle cx="6.5" cy="17.5" r="4.5" /><rect x="13" y="13" width="9" height="9" rx="1.5" /></svg>
			<span>Nuzlocke LoL</span>
		</a>
		{#if session.me}
			<nav class="links" aria-label="Navigation principale">
				{#each links as link (link.href)}
					<a href={link.href} aria-current={link.current ? 'page' : undefined}>{link.label}</a>
				{/each}
			</nav>
			<div class="user">
				{#if session.me.user.avatar_url}
					<img src={session.me.user.avatar_url} alt="" width="28" height="28" />
				{:else}
					<span class="initial" aria-hidden="true">{session.me.user.display_name.slice(0, 1)}</span>
				{/if}
				<span class="name">{session.me.user.display_name}</span>
				<button class="btn ghost small" onclick={logout}>Se déconnecter</button>
			</div>
			<button
				class="icon-btn menu-toggle"
				aria-expanded={menuOpen}
				aria-controls="menu-mobile"
				aria-label={menuOpen ? 'Fermer le menu' : 'Ouvrir le menu'}
				onclick={() => (menuOpen = !menuOpen)}
			>
				<Icon name={menuOpen ? 'close' : 'menu'} size={20} />
			</button>
		{/if}
	</div>
	{#if session.me && menuOpen}
		<nav id="menu-mobile" class="mobile" aria-label="Navigation principale">
			{#each links as link (link.href)}
				<a href={link.href} aria-current={link.current ? 'page' : undefined}>{link.label}</a>
			{/each}
			<div class="mobile-user">
				<span class="muted">Connecté : {session.me.user.display_name}</span>
				<button class="btn" onclick={logout}><Icon name="logout" />Se déconnecter</button>
			</div>
		</nav>
	{/if}
</header>

<main>
	{#if session.loaded}
		{@render children()}
	{:else}
		<div class="boot" aria-busy="true" aria-label="Chargement">
			<div class="skeleton" style="height: 40px; width: 40%"></div>
			<div class="skeleton" style="height: 240px"></div>
		</div>
	{/if}
</main>

<div class="toasts" aria-live="polite">
	{#each toasts.items as toast (toast.id)}
		<div class="toast {toast.kind}" role={toast.kind === 'error' ? 'alert' : 'status'}>
			<p>{toast.text}</p>
			{#if toast.details}
				<button class="btn small ghost" onclick={() => copyDetails(toast.details ?? '')}>
					<Icon name="copy" />Copier les détails
				</button>
			{/if}
			<button class="icon-btn small" aria-label="Fermer la notification" onclick={() => toasts.dismiss(toast.id)}>
				<Icon name="close" />
			</button>
		</div>
	{/each}
</div>

{#if confirmation.current}
	{@const request = confirmation.current}
	<Dialog open title={request.title} role="alertdialog" description={request.body} onclose={() => confirmation.answer(false)}>
		{#snippet footer()}
			<!-- Annuler reçoit le focus à l'ouverture : Entrée n'exécute jamais l'action par défaut. -->
			<!-- svelte-ignore a11y_autofocus -->
			<button class="btn" autofocus onclick={() => confirmation.answer(false)}>Annuler</button>
			<button class="btn {request.tone}" onclick={() => confirmation.answer(true)}>{request.confirmLabel}</button>
		{/snippet}
	</Dialog>
{/if}

<style>
	.topbar {
		position: sticky;
		top: 0;
		z-index: var(--z-sticky);
		background: var(--surface-0);
		border-bottom: 1px solid var(--border-1);
	}

	.bar {
		display: flex;
		align-items: center;
		gap: var(--space-8);
		height: 72px;
		width: min(100% - 2 * clamp(var(--space-6), 5.6vw, 80px), var(--vp-wide));
		margin: 0 auto;
	}

	.brand {
		display: flex;
		align-items: center;
		gap: var(--space-2);
		min-height: var(--hit);
		color: var(--fg);
		font-family: var(--font-brand);
		font-size: 1.25rem;
		font-weight: var(--weight-regular);
		letter-spacing: -0.02em;
		text-decoration: none;
		white-space: nowrap;
	}

	.brand .mark {
		fill: currentColor;
		flex: none;
	}

	.links {
		display: flex;
		align-self: stretch;
		gap: var(--space-6);
		flex: 1;
	}

	.links a {
		display: flex;
		align-items: center;
		color: var(--fg-2);
		font-size: 0.9375rem;
		font-weight: var(--weight-medium);
		text-decoration: none;
		border-bottom: 2px solid transparent;
		margin-bottom: -1px;
		transition:
			color var(--motion-150) ease,
			border-color var(--motion-150) ease;
	}

	.links a:hover {
		color: var(--fg);
		text-decoration: none;
	}

	.links a[aria-current='page'] {
		color: var(--fg);
		border-bottom-color: var(--accent);
	}

	.user {
		display: flex;
		align-items: center;
		gap: var(--space-3);
		font-size: var(--text-secondary);
	}

	.user img,
	.initial {
		width: 28px;
		height: 28px;
		border-radius: 50%;
	}

	.initial {
		display: grid;
		place-items: center;
		background: var(--surface-2);
		border: 1px solid var(--border-2);
		font-size: var(--text-meta);
		font-weight: var(--weight-semibold);
	}

	.menu-toggle {
		display: none;
		margin-left: auto;
	}

	.mobile {
		display: flex;
		flex-direction: column;
		padding: var(--space-2) var(--space-4) var(--space-4);
		border-top: 1px solid var(--border-1);
		background: var(--surface-1);
	}

	.mobile a {
		text-decoration: none;
		display: flex;
		align-items: center;
		min-height: var(--hit);
		padding: 0 var(--space-3);
		border-radius: var(--radius-small);
		color: var(--fg-2);
		font-weight: var(--weight-medium);
	}

	.mobile a[aria-current='page'] {
		color: var(--fg);
		background: var(--surface-2);
		box-shadow: inset 2px 0 0 var(--accent);
	}

	.mobile-user {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-3);
		margin-top: var(--space-2);
		padding: var(--space-3) var(--space-3) 0;
		border-top: 1px solid var(--border-1);
		font-size: var(--text-secondary);
	}

	main {
		width: min(100% - 2 * clamp(var(--space-6), 5.6vw, 80px), var(--vp-wide));
		margin: 0 auto;
		padding: var(--space-12) 0 var(--space-16);
	}

	.boot {
		display: flex;
		flex-direction: column;
		gap: var(--space-6);
	}

	.toasts {
		position: fixed;
		bottom: var(--space-4);
		right: var(--space-4);
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
		z-index: var(--z-toast);
		width: min(420px, calc(100vw - 2 * var(--space-4)));
	}

	.toast {
		display: flex;
		align-items: center;
		flex-wrap: wrap;
		gap: var(--space-2);
		padding: var(--space-2) var(--space-2) var(--space-2) var(--space-4);
		border-radius: var(--radius);
		border: 1px solid var(--border-2);
		border-left: 3px solid var(--fg-3);
		background: var(--surface-2);
		box-shadow: var(--edge), var(--shadow-2);
		font-size: var(--text-secondary);
		animation: toast-in var(--motion-200) var(--ease-out);
	}

	.toast p {
		flex: 1 1 200px;
	}

	.toast.error {
		border-left-color: var(--danger);
	}

	.toast.success {
		border-left-color: var(--success);
	}

	@keyframes toast-in {
		from {
			opacity: 0;
			transform: translateY(8px);
		}
	}

	@media (max-width: 767.98px) {
		.links,
		.user {
			display: none;
		}

		.menu-toggle {
			display: inline-grid;
		}

		.bar {
			height: 56px;
		}

		main {
			padding-top: var(--space-8);
		}
	}
</style>
