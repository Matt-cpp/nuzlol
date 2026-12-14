<!--
	Surface superposée basée sur <dialog> natif (showModal) : piège de focus, Échap, fond inerte
	et retour du focus au déclencheur sont gérés par le navigateur.
	- variant "modal"  : boîte centrée (confirmations, roue) ;
	- variant "drawer" : panneau latéral à droite (formulaires courts), plein écran sur mobile.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import Icon from '#lib/components/Icon.svelte';

	let {
		open,
		title,
		onclose,
		variant = 'modal',
		role = 'dialog',
		description,
		closeButton = false,
		closeOnBackdrop = true,
		children,
		footer
	}: {
		open: boolean;
		title: string;
		onclose: () => void;
		variant?: 'modal' | 'drawer';
		role?: 'dialog' | 'alertdialog';
		description?: string;
		closeButton?: boolean;
		closeOnBackdrop?: boolean;
		children?: Snippet;
		footer?: Snippet;
	} = $props();

	const id = $props.id();
	let element: HTMLDialogElement;

	// Le navigateur rend le focus au déclencheur sur close(), mais pas quand le composant est
	// démonté (confirmation, roue) : on le rend nous-mêmes dans ce cas.
	let trigger: HTMLElement | null = null;

	function restoreFocus() {
		if (trigger?.isConnected) trigger.focus();
		trigger = null;
	}

	$effect(() => {
		if (open && !element.open) {
			trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null;
			element.showModal();
		} else if (!open && element.open) {
			element.close();
			restoreFocus();
		}
	});

	$effect(() => restoreFocus);

	function oncancel(event: Event) {
		// Échap : on laisse le parent décider (il remet `open` à false).
		event.preventDefault();
		onclose();
	}

	function onclick(event: MouseEvent) {
		if (event.target === element && closeOnBackdrop) onclose();
	}
</script>

<dialog
	bind:this={element}
	class={variant}
	{role}
	aria-labelledby="{id}-title"
	aria-describedby={description ? `${id}-desc` : undefined}
	{oncancel}
	{onclick}
>
	<div class="surface">
		<header>
			<h2 id="{id}-title">{title}</h2>
			{#if closeButton}
				<button type="button" class="icon-btn" aria-label="Fermer" data-tooltip="Fermer" onclick={onclose}>
					<Icon name="close" size={18} />
				</button>
			{/if}
		</header>
		{#if description}<p id="{id}-desc" class="description">{description}</p>{/if}
		{#if children}<div class="body">{@render children()}</div>{/if}
		{#if footer}<footer>{@render footer()}</footer>{/if}
	</div>
</dialog>

<style>
	dialog {
		padding: 0;
		border: 1px solid var(--border-2);
		background: var(--surface-3);
		color: var(--fg);
		box-shadow: var(--edge), var(--shadow-3);
		opacity: 1;
		transition:
			opacity var(--motion-200) var(--ease-out),
			transform var(--motion-200) var(--ease-out),
			overlay var(--motion-200) allow-discrete,
			display var(--motion-200) allow-discrete;
	}

	dialog::backdrop {
		background: var(--scrim);
		opacity: 1;
		transition:
			opacity var(--motion-200) var(--ease-out),
			overlay var(--motion-200) allow-discrete,
			display var(--motion-200) allow-discrete;
	}

	dialog:not([open]),
	dialog:not([open])::backdrop {
		opacity: 0;
		transition-duration: var(--motion-150);
		transition-timing-function: var(--ease-in);
	}

	@starting-style {
		dialog[open],
		dialog[open]::backdrop {
			opacity: 0;
		}
	}

	.surface {
		display: flex;
		flex-direction: column;
		gap: var(--space-4);
		padding: var(--space-6);
		max-height: inherit;
	}

	header {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-4);
	}

	h2 {
		font-size: var(--text-h3);
	}

	.description {
		color: var(--fg-2);
		margin-top: calc(-1 * var(--space-2));
	}

	footer {
		display: flex;
		flex-wrap: wrap;
		justify-content: flex-end;
		gap: var(--space-2);
		padding-top: var(--space-2);
	}

	/* Boîte centrée */
	.modal {
		width: min(480px, calc(100vw - 2 * var(--space-4)));
		max-height: calc(100dvh - 2 * var(--space-4));
		border-radius: var(--radius);
		overflow: auto;
	}

	.modal:not([open]) {
		transform: scale(0.98);
	}

	@starting-style {
		.modal[open] {
			transform: scale(0.98);
		}
	}

	/* Panneau latéral */
	.drawer {
		width: min(460px, 100vw);
		max-width: 100vw;
		height: 100dvh;
		max-height: 100dvh;
		margin: 0 0 0 auto;
		border-width: 0 0 0 1px;
		border-radius: 0;
		overflow: auto;
	}

	.drawer .surface {
		min-height: 100%;
	}

	.drawer .body {
		flex: 1;
	}

	.drawer footer {
		position: sticky;
		bottom: calc(-1 * var(--space-6));
		margin: 0 calc(-1 * var(--space-6)) calc(-1 * var(--space-6));
		padding: var(--space-4) var(--space-6);
		background: var(--surface-3);
		border-top: 1px solid var(--border-1);
	}

	.drawer:not([open]) {
		transform: translateX(100%);
	}

	@starting-style {
		.drawer[open] {
			transform: translateX(100%);
		}
	}

	@media (prefers-reduced-motion: reduce) {
		.modal:not([open]),
		.drawer:not([open]) {
			transform: none;
		}

		@starting-style {
			.modal[open],
			.drawer[open] {
				transform: none;
			}
		}
	}
</style>
