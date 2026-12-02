"""Logica de negocio para registro de partos (NAC-01)."""

from sqlalchemy.orm import Session


class ErrorNacimiento(ValueError):
    """Error de validacion durante el registro de un parto."""


def registrar_nacimiento(
    db: Session,
):
    """Registra un parto y genera las crias correspondientes."""
    raise NotImplementedError()