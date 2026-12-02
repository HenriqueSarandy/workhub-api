"""Tratamento de erros: toda resposta de erro tem o formato {"detail": "mensagem"}."""
from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


def erro(status: int, detail: str) -> HTTPException:
    """Atalho para levantar erros de negócio: raise erro(404, "Sala não encontrada.")"""
    return HTTPException(status_code=status, detail=detail)


def registrar_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException):
        # Rota (ou método) inexistente: mesma mensagem do mock.
        if exc.status_code in (404, 405) and exc.detail in ("Not Found", "Method Not Allowed"):
            return JSONResponse(
                {"detail": f"Rota não encontrada: {request.method} {request.url.path}"}, status_code=404
            )
        return JSONResponse({"detail": str(exc.detail)}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_: Request, __: RequestValidationError):
        # O FastAPI devolveria uma lista em "detail"; o contrato exige uma string.
        return JSONResponse({"detail": "Dados inválidos. Verifique os campos informados."}, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected_error_handler(_: Request, __: Exception):
        return JSONResponse({"detail": "Erro interno no servidor."}, status_code=500)
