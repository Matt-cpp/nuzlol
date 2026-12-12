// État partagé de l'application : utilisateur connecté, catalogue des champions, notifications.

import { ApiError, api } from '#lib/api.ts';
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
}

class Toasts {
	items = $state<Toast[]>([]);
	#next = 1;

	push(text: string, kind: Toast['kind'] = 'info'): void {
		const id = this.#next++;
		this.items.push({ id, text, kind });
		setTimeout(() => this.dismiss(id), kind === 'error' ? 7000 : 4000);
	}

	dismiss(id: number): void {
		this.items = this.items.filter((t) => t.id !== id);
	}
}

export const session = new Session();
export const champions = new Champions();
export const toasts = new Toasts();
