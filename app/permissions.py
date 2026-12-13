"""Control de acceso por rol: única fuente de verdad para backend y plantillas."""

from copy import deepcopy
from dataclasses import dataclass

ROLE_LABELS = {
    "admin": "Administrador",
    "analyst": "Analista",
    "consulta": "Consulta",
}

# Rol aplicado cuando no se indica ninguno (mínimo privilegio).
DEFAULT_ROLE = "consulta"

SECTION_ACCESS = {
    "executive": {"admin", "analyst", "consulta"},
    "indicators": {"admin", "analyst"},
    "results": {"admin", "analyst"},
    "observations": {"admin", "analyst"},
    "conclusions": {"admin"},
    "costs": {"admin"},
}

# Campos del JSON que alimentan cada sección restringida.
SECTION_FIELDS = {
    "indicators": ("summary",),
    "results": ("units", "channels", "processes", "columns", "rows"),
    "observations": ("observations",),
    "conclusions": ("conclusions",),
    "costs": ("total_cost",),
}

PUBLIC_FIELDS = (
    "template",
    "title",
    "category",
    "description",
    "currency",
    "company",
    "period",
    "signature",
    # Texto visible para todos los roles: no debe incluir cifras reservadas.
    "executive_summary",
)


@dataclass(frozen=True)
class UserContext:
    """Identity that requests a report.

    Es el contrato para un futuro módulo de autenticación: quien integre el
    sistema debe construirlo a partir de la sesión, no de la petición.
    """

    role: str = DEFAULT_ROLE

    def __post_init__(self):
        if self.role not in ROLE_LABELS:
            raise ValueError(f"El rol indicado no es válido: {self.role!r}")


def can_view_section(role, section):
    """Return whether ``role`` may see ``section``; unknown sections are denied."""
    return role in SECTION_ACCESS.get(section, set())


def filter_report_for_role(report, role):
    """Return a copy of ``report`` containing only the data ``role`` may read.

    Los datos restringidos se eliminan antes de renderizar, así que ninguna
    plantilla (ni una escrita en el editor) puede mostrarlos. Los campos no
    declarados solo llegan al administrador.
    """
    if role == "admin":
        return deepcopy(report)

    allowed = set(PUBLIC_FIELDS)
    for section, fields in SECTION_FIELDS.items():
        if can_view_section(role, section):
            allowed.update(fields)
    return {key: deepcopy(value) for key, value in report.items() if key in allowed}


def register_permissions(environment):
    """Expose the permission helpers to a Jinja2 environment."""
    environment.globals.update(
        can_view_section=can_view_section,
        role_labels=ROLE_LABELS,
    )
