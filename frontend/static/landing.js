// Page d'accueil statique : un joueur déjà connecté part directement vers l'application ;
// sans Discord configuré (développement), les boutons de connexion mènent à la connexion locale.

const params = new URLSearchParams(location.search);
if (params.get('login') === 'failed') {
	const notice = document.createElement('p');
	notice.className = 'hero-notice';
	notice.setAttribute('role', 'alert');
	notice.textContent = 'La connexion Discord a échoué. Réessaie dans un instant.';
	document.querySelector('.hero__text')?.prepend(notice);
}

try {
	const me = await fetch('/api/me', { credentials: 'same-origin' });
	if (me.ok) location.replace('/app');
} catch {
	// API injoignable : la page reste une simple vitrine.
}

try {
	const response = await fetch('/api/auth/config', { credentials: 'same-origin' });
	if (response.ok) {
		const config = await response.json();
		if (!config.discord && config.dev_login) {
			for (const link of document.querySelectorAll('a[data-login]')) link.href = '/app';
		}
	}
} catch {
	// Sans réponse, les boutons gardent la connexion Discord.
}
