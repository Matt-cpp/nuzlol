// État partagé de l'application : utilisateur connecté, catalogue des champions, notifications.

import { ApiError, api, errorDetails, errorMessage } from '#lib/api.ts';
import type { Champion, Me } from '#lib/types.ts';

const DDRAGON = 'https://ddragon.leagueoflegends.com';

class Session {
	me = $state<Me | null>(null);
	loaded = $state(false);

	async refresh(): Promise<Me | null> {
		try {
			this.me = await api.get<Me>('/me');
		} catch (error) {
			if (!(error instanceof ApiError && error.status === 401)) throw error;
			this.me = null;
		} finally {
			this.loaded = true;
		}
		return this.me;
	}
}

class Champions {
	byKey = $state<Record<number, Champion>>({});
	list = $state<Champion[]>([]);
	#loading: Promise<void> | null = null;

	load(): Promise<void> {
		this.#loading ??= api.get<Champion[]>('/champions').then((list) => {
			this.list = list;
			this.byKey = Object.fromEntries(list.map((c) => [c.key, c]));
		});
		return this.#loading;
	}

	name(key: number): string {
		return this.byKey[key]?.name ?? `Champion ${key}`;
	}

	icon(key: number): string | null {
		const champion = this.byKey[key];
		return champion
			? `${DDRAGON}/cdn/${champion.ddragon_version}/img/champion/${champion.image}`
			: null;
	}

	profileIcon(id: number): string {
		const version = this.list[0]?.ddragon_version ?? '15.1.1';
		return `${DDRAGON}/cdn/${version}/img/profileicon/${id}.png`;
	}
}

export interface Toast {
	id: number;
	text: string;
	kind: 'info' | 'error' | 'success';
	/** Détails techniques à copier pour le support (jamais affichés tels quels). */
	details?: string;
}

class Toasts {
	items = $state<Toast[]>([]);
	#next = 1;

	push(text: string, kind: Toast['kind'] = 'info', details?: string): void {
		const id = this.#next++;
		this.items.push({ id, text, kind, details });
		setTimeout(() => this.dismiss(id), kind === 'error' ? 8000 : 4000);
	}

	/** Notification d'erreur : message lisible + détails techniques copiables. */
	error(error: unknown): void {
		this.push(errorMessage(error), 'error', errorDetails(error));
	}

	dismiss(id: number): void {
		this.items = this.items.filter((t) => t.id !== id);
	}
}

export interface ConfirmRequest {
	title: string;
	body: string;
	confirmLabel: string;
	tone: 'danger' | 'primary';
}

/** Boîte de confirmation unique (rendue par le layout) : `await confirmation.ask({...})`. */
class Confirmation {
	current = $state<ConfirmRequest | null>(null);
	#resolve: ((ok: boolean) => void) | null = null;

	ask(request: Omit<ConfirmRequest, 'tone'> & { tone?: ConfirmRequest['tone'] }): Promise<boolean> {
		this.#resolve?.(false);
		this.current = { tone: 'danger', ...request };
		return new Promise((resolve) => (this.#resolve = resolve));
	}

	answer(ok: boolean): void {
		this.#resolve?.(ok);
		this.#resolve = null;
		this.current = null;
	}
}

/** Brouillons de formulaires conservés dans le navigateur (aucune perte en cas de rechargement). */
export const drafts = {
	load<T>(key: string): T | null {
		try {
			const raw = localStorage.getItem(`nuzlol:draft:${key}`);
			return raw ? (JSON.parse(raw) as T) : null;
		} catch {
			return null;
		}
	},
	save(key: string, value: unknown): void {
		try {
			localStorage.setItem(`nuzlol:draft:${key}`, JSON.stringify(value));
		} catch {
			// stockage plein ou désactivé : on continue sans brouillon
		}
	},
	clear(key: string): void {
		localStorage.removeItem(`nuzlol:draft:${key}`);
	}
};

export const session = new Session();
export const champions = new Champions();
export const toasts = new Toasts();
export const confirmation = new Confirmation();
