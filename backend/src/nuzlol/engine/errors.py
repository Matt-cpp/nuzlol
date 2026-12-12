from __future__ import annotations


class RuleViolation(Exception):
    """Commande refusée par les règles (ex. starter hors de la proposition).

    L'événement n'est pas enregistré et l'état ne change pas.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class AlreadyProcessed(RuleViolation):
    """Le même match a déjà été appliqué pour ce membre : il n'est jamais rejoué."""

    def __init__(self, match_id: str) -> None:
        super().__init__("already_processed", f"Le match {match_id} est déjà traité")
        self.match_id = match_id
