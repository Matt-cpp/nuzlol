// Client HTTP de l'API (même origine : le cookie de session part automatiquement).

export class ApiError extends Error {
	constructor(
		readonly status: number,
		readonly code: string,
		message: string
	) {
		super(message);
	}
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
	let response: Response;
	try {
		response = await fetch(`/api${path}`, {
			method,
			headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
			body: body === undefined ? undefined : JSON.stringify(body),
			credentials: 'same-origin'
		});
	} catch {
		throw new ApiError(0, 'network_error', 'Serveur injoignable. Vérifie ta connexion, puis réessaie.');
	}
	if (response.status === 204) return undefined as T;
	const data: unknown = await response.json().catch(() => null);
	if (!response.ok) {
		const error = (data as { error?: { code?: string; message?: string } } | null)?.error;
		throw new ApiError(
			response.status,
			error?.code ?? 'http_error',
			error?.message ?? 'Le serveur n’a pas pu traiter la demande. Réessaie dans un instant.'
		);
	}
	return data as T;
}

export const api = {
	get: <T>(path: string) => request<T>('GET', path),
	post: <T>(path: string, body: unknown = {}) => request<T>('POST', path, body),
	put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
	delete: <T = void>(path: string) => request<T>('DELETE', path)
};

export function errorMessage(error: unknown): string {
	if (error instanceof ApiError) return error.message;
	return 'Une erreur inattendue a interrompu l’action. Réessaie ; si elle persiste, copie les détails pour le support.';
}

/** Détails techniques (code HTTP, code d'erreur) pour « Copier les détails » ; jamais affichés. */
export function errorDetails(error: unknown): string | undefined {
	if (error instanceof ApiError) {
		return error.status >= 500 || error.status === 0 ? `HTTP ${error.status} · ${error.code} · ${error.message}` : undefined;
	}
	if (error instanceof Error) return `${error.name}: ${error.message}\n${error.stack ?? ''}`;
	return String(error);
}
