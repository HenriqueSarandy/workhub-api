"""Modelos de resposta (Pydantic). Servem de contrato e de documentação em /docs.

A validação dos corpos de entrada é feita à mão nos routers, de propósito: o mock do front
define mensagens e ordem de validação específicas ("Campos obrigatórios ausentes: ...").
"""
from typing import Optional

from pydantic import BaseModel


class Erro(BaseModel):
    detail: str


class Health(BaseModel):
    status: str


class Unidade(BaseModel):
    id: int
    nome: str
    endereco: str
    cidade: str


class Sala(BaseModel):
    id: int
    unidade_id: int
    nome: str
    capacidade: int
    situacao: str  # DISPONIVEL | INDISPONIVEL
    descricao: str


class Cliente(BaseModel):
    id: int
    nome: str
    email: str
    telefone: str
    documento: str


class Reserva(BaseModel):
    id: int
    codigo: str
    cliente_id: int
    sala_id: int
    inicio: str  # 2026-12-10T14:00:00 (sem fuso)
    fim: str
    participantes: int
    status: str  # AGENDADA | REALIZADA | CANCELADA
    criado_em: str
    cancelado_em: Optional[str] = None


class RelatorioLinha(BaseModel):
    sala_id: int
    sala_nome: str
    unidade_nome: str
    total_reservas: int
    agendadas: int
    realizadas: int
    canceladas: int
    horas_reservadas: float
