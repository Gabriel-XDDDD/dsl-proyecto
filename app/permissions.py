ROLE_LABELS = {
    "admin": "Administrador",
    "manager": "Gerencia",
    "analyst": "Analista",
}


def can_view_section(current_role, allowed_roles):
    """Return whether a role may render a protected template section."""
    return current_role in set(allowed_roles)


def register_permissions(app):
    app.jinja_env.globals.update(
        can_view_section=can_view_section,
        role_labels=ROLE_LABELS,
    )

