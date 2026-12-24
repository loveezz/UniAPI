"""Точка входа ASGI."""

from importlib import import_module

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import DataError, IntegrityError

from generated import domain, entities

project = domain["project"]
app = FastAPI(title=project["name"], description=project["description"])
prefix = project["base_url"]
if domain["auth"]["enabled"]:
    app.include_router(import_module("app.routers.auth").router, prefix=prefix)
for name in entities:
    app.include_router(import_module("generated.routers." + name).router, prefix=prefix)


@app.exception_handler(IntegrityError)
@app.exception_handler(DataError)
async def integrity(request: Request, exc: Exception) -> Response:
    """Не раскрывать параметры SQL."""
    return JSONResponse(
        {"detail": "Проверьте уникальность, ограничения и ссылки на другие записи"}, 409
    )


@app.exception_handler(RequestValidationError)
async def validation(request: Request, exc: RequestValidationError) -> Response:
    """Не возвращать пароль или прочие исходные данные."""
    return JSONResponse(
        {
            "detail": " · ".join(
                f"{err['loc'][-1]} — {err['msg']}" for err in exc.errors()
            )
        },
        422,
    )


@app.exception_handler(Exception)
async def server_error(request: Request, exc: Exception) -> Response:
    """Не раскрывать внутренние ошибки API."""
    return JSONResponse({"detail": "Ошибка сервера"}, 500)


if domain.get("generation", {}).get("frontend", True):
    from fastapi.staticfiles import StaticFiles

    from app.routers.pages import install_pages

    app.mount("/theme", StaticFiles(directory="generated/static"))
    install_pages(app)
